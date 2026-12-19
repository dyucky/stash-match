"""Creating accounts for other people, and alerting the owner."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main
from contextlib import contextmanager

from app.auth import COOKIE, AccountError, Accounts, AccountTaken, check_email
from app.mail import Mailer
from app.db import Database

PASSWORD = "sample-password-for-tests"


class FakeMailer:
    def __init__(self, outcome="sent"):
        self.outcome = outcome
        self.sent = []

    def send(self, subject, body):
        self.sent.append((subject, body))
        return self.outcome


@pytest.fixture
def mailer():
    fake = FakeMailer()
    main.app.dependency_overrides[main.get_mailer] = lambda: fake
    yield fake
    main.app.dependency_overrides.pop(main.get_mailer, None)


def signed_in(state, username):
    token = state.accounts.sign_in(username, PASSWORD)
    return TestClient(main.app, cookies={COOKIE: token})


@pytest.fixture
def owner(state, quick_hash):
    state.accounts.create("owner", PASSWORD)
    return signed_in(state, "owner")


def new_user(http, username="friend", email="Friend@Example.COM", password=PASSWORD):
    return http.post("/api/users", json={"username": username, "email": email, "password": password})


def test_owner_creates_an_account_and_is_emailed(owner, state, mailer):
    response = new_user(owner)
    assert response.status_code == 201
    assert response.json() == {"username": "friend", "email": "Friend@example.com", "alert": "sent"}
    ((subject, body),) = mailer.sent
    assert subject == "New Stash Match account: friend"
    assert "Email: Friend@example.com" in body and "Created by: owner" in body
    assert PASSWORD not in body
    # They can sign in, but can't manage accounts.
    friend = signed_in(state, "friend")
    assert friend.get("/api/me").json() == {"username": "friend", "owner": False}
    assert owner.get("/api/me").json() == {"username": "owner", "owner": True}


@pytest.mark.parametrize("outcome", ["not_set_up", "failed"])
def test_account_is_made_even_if_the_email_isnt(owner, mailer, outcome):
    mailer.outcome = outcome
    response = new_user(owner)
    assert response.status_code == 201 and response.json()["alert"] == outcome


def test_only_the_owner_can_manage_accounts(owner, state, mailer):
    new_user(owner)
    friend = signed_in(state, "friend")
    assert new_user(friend, "other", "other@example.com").status_code == 403
    assert friend.get("/api/users").status_code == 403
    assert TestClient(main.app).get("/api/users").status_code == 401
    assert len(mailer.sent) == 1


def test_any_password_length_is_allowed(owner, state, mailer):
    assert new_user(owner, password="ab").status_code == 201
    assert state.accounts.sign_in("friend", "ab") is not None


def test_accounts_are_listed_for_the_owner(owner, mailer):
    new_user(owner)
    listed = owner.get("/api/users").json()["users"]
    assert [(u["username"], u["email"]) for u in listed] == [("owner", None), ("friend", "Friend@example.com")]
    assert all("password" not in str(u) for u in listed)


@pytest.mark.parametrize(
    ("details", "status", "message"),
    [
        ({"email": "friend@example.com"}, 409, "already in use"),  # any case
        ({"email": "FRIEND@EXAMPLE.COM", "username": "other"}, 409, "already in use"),
        ({"username": "FRIEND", "email": "new@example.com"}, 409, "username is taken"),
        ({"username": "Owner", "email": "new@example.com"}, 409, "username is taken"),
        ({"email": "not an address"}, 400, "valid email"),
        ({"email": ""}, 400, "valid email"),
        ({"password": ""}, 400, "Enter a password"),
        ({"username": " "}, 400, "username"),
    ],
)
def test_bad_or_taken_details_are_refused(owner, mailer, details, status, message):
    assert new_user(owner).status_code == 201
    response = new_user(owner, **{"username": "other", "email": "other@example.com", **details})
    assert response.status_code == status and message in response.json()["detail"]
    assert len(mailer.sent) == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" Ann.Lee+yarn@Mail.Example.org ", "Ann.Lee+yarn@mail.example.org"),
        ("o'brien@example.co.uk", "o'brien@example.co.uk"),
        ("a@b.io", "a@b.io"),
    ],
)
def test_valid_emails(text, expected):
    assert check_email(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "plain",
        "@example.com",
        "name@",
        "name@example",
        "name@example.c",
        "name@example.123",
        "name@-example.com",
        "name@exa_mple.com",
        "name..dots@example.com",
        ".name@example.com",
        "two@@example.com",
        "has space@example.com",
        "name@example..com",
        "x" * 65 + "@example.com",
        "x@" + "a" * 250 + ".com",
    ],
)
def test_invalid_emails(text):
    with pytest.raises(AccountError):
        check_email(text)


def test_email_is_added_to_an_older_database(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:  # as made before email addresses
        db.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL"
            " UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        db.execute("INSERT INTO users (username, password_hash, created_at) VALUES ('me', 'x', 't')")
    db = Database(path)
    Database(path)  # opening again changes nothing
    with db.open() as conn:
        assert [tuple(r) for r in conn.execute("SELECT username, email FROM users")] == [("me", None)]
        conn.execute("UPDATE users SET email = 'me@example.com'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at, email)"
                " VALUES ('you', 'x', 't', 'ME@example.com')"
            )


def test_accounts_page_needs_sign_in(owner):
    assert TestClient(main.app, follow_redirects=False).get("/users.html").status_code == 303
    assert owner.get("/users.html").status_code == 200


def test_two_people_adding_the_same_email_at_once(tmp_path, quick_hash):
    class Racing(Database):
        """Hides existing rows from the checks, as if the other account was added just after."""

        @contextmanager
        def open(self):
            with super().open() as db:
                yield _HideChecks(db)

    accounts = Accounts(Racing(tmp_path / "r.db"))
    accounts.create("first", PASSWORD, "same@example.com")
    with pytest.raises(AccountTaken, match="already in use"):
        accounts.create("second", PASSWORD, "same@example.com")


class _HideChecks:
    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        return getattr(self._db, name)

    def execute(self, sql, params=()):
        if sql.startswith("SELECT 1 FROM users"):
            return self._db.execute("SELECT 1 WHERE 0")
        return self._db.execute(sql, params)


def test_mail_uses_the_sites_settings():
    assert isinstance(main.get_mailer(), Mailer)
