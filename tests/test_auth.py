import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main
from app.auth import (
    COOKIE,
    MAX_FAILURES,
    SESSION_SECONDS,
    Accounts,
    AccountTaken,
    TooManyAttempts,
    hash_password,
    password_matches,
)
from app.config import Settings
from app.db import Database
from scripts import set_login

PASSWORD = "sample-password-for-tests"


@pytest.fixture
def http(state, quick_hash):
    state.accounts.create("sample", PASSWORD)
    return TestClient(main.app, follow_redirects=False)


def sign_in(http, username="sample", password=PASSWORD, **kw):
    return http.post("/api/login", json={"username": username, "password": password}, **kw)


def test_hashes_are_salted_and_checked():
    stored = hash_password(PASSWORD)
    assert stored != hash_password(PASSWORD) and PASSWORD not in stored
    assert password_matches(PASSWORD, stored)
    assert not password_matches("wrong", stored)


@pytest.mark.parametrize("path", ["/", "/index.html", "/history.html", "/docs"])
def test_pages_send_signed_out_visitors_to_login(http, path):
    response = http.get(path)
    assert response.status_code == 303
    # Relative, so it still works when the site is served under /stash-match/.
    assert response.headers["location"] == "login.html"


@pytest.mark.parametrize("path", ["options", "yarns?q=ab", "history", "history/1"])
def test_api_refuses_signed_out_visitors(http, path):
    assert http.get(f"/api/{path}").status_code == 401


def test_deeper_paths_redirect_to_the_right_place(http):
    assert http.get("/a/b/c").headers["location"] == "../../login.html"


def test_login_page_and_its_files_are_open(http):
    for path in ("/login.html", "/signup.html", "/login.js", "/style.css"):
        assert http.get(path).status_code == 200


def test_sign_in_then_out(http):
    response = sign_in(http, username="SAMPLE")  # capitals don't matter in usernames
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert http.get("/api/options").status_code == 200

    token = http.cookies[COOKIE]
    assert http.post("/api/logout").status_code == 204
    assert http.get("/api/options").status_code == 401
    # A copied cookie stops working too.
    assert http.get("/api/options", headers={"Cookie": f"{COOKIE}={token}"}).status_code == 401


def test_cookie_is_https_only_behind_an_https_proxy(http):
    response = sign_in(http, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in response.headers["set-cookie"].lower()


@pytest.mark.parametrize("details", [{"password": "wrong"}, {"username": "other"}])
def test_wrong_details_are_refused_without_saying_which(http, details):
    response = sign_in(http, **details)
    assert response.status_code == 401
    assert response.json()["detail"] == "That username or password isn't right."
    assert "set-cookie" not in response.headers


def test_site_without_accounts_stays_closed():
    http = TestClient(main.app)
    response = sign_in(http)
    assert response.status_code == 503 and "Create one" in response.json()["detail"]
    assert http.get("/api/options").status_code == 401


def sign_up(http, username="owner", password=PASSWORD):
    return http.post("/api/signup", json={"username": username, "password": password})


def test_first_account_can_be_created_and_is_signed_in(quick_hash):
    http = TestClient(main.app)
    assert http.get("/api/signup").json() == {"open": True}
    assert sign_up(http, " owner ").status_code == 204
    assert http.get("/api/options").status_code == 200
    assert http.get("/api/signup").json() == {"open": False}
    assert sign_in(TestClient(main.app), "owner").status_code == 204


def test_signup_closes_after_the_first_account(http, state):
    response = sign_up(http, "intruder")
    assert response.status_code == 403 and "set-cookie" not in response.headers
    assert sign_in(http, "intruder").status_code == 401
    # Even if two people submit at the same moment.
    assert not state.accounts.create_first("intruder", PASSWORD)


@pytest.mark.parametrize(
    ("username", "password", "message"),
    [("  ", PASSWORD, "username"), ("x" * 51, PASSWORD, "username"), ("owner", "short", "12")],
)
def test_bad_signup_details_are_explained(username, password, message):
    http = TestClient(main.app)
    response = sign_up(http, username, password)
    assert response.status_code == 400 and message in response.json()["detail"]
    assert password not in response.text
    assert http.get("/api/signup").json() == {"open": True}


@pytest.fixture
def accounts(tmp_path, quick_hash):
    now = [0.0]
    made = Accounts(Database(tmp_path / "a.db"), clock=lambda: now[0])
    made.now = now
    made.create("sample", PASSWORD)
    return made


def test_sessions_expire_and_bad_tokens_are_refused(accounts):
    token = accounts.sign_in("sample", PASSWORD)
    assert accounts.user_for(token) == 1
    assert accounts.user_for(None) is None
    assert accounts.user_for(token + "x") is None
    accounts.now[0] = SESSION_SECONDS
    assert accounts.user_for(token) is None


def test_neither_passwords_nor_tokens_are_stored(accounts, tmp_path):
    token = accounts.sign_in("sample", PASSWORD)
    stored = (tmp_path / "a.db").read_bytes()
    assert token.encode() not in stored and PASSWORD.encode() not in stored


def test_resetting_a_password_signs_out_everywhere(accounts):
    token = accounts.sign_in("sample", PASSWORD)
    assert accounts.reset_password("sample", "another-sample-password")
    assert accounts.user_for(token) is None
    assert accounts.sign_in("sample", PASSWORD) is None
    assert accounts.sign_in("sample", "another-sample-password")
    assert not accounts.reset_password("nobody", "x")


def test_usernames_are_unique(accounts):
    with pytest.raises(AccountTaken, match="username is taken"):
        accounts.create("Sample", PASSWORD)


def test_guessing_is_limited_then_allowed_again(accounts):
    for _ in range(MAX_FAILURES):
        assert accounts.sign_in("sample", "wrong") is None
    with pytest.raises(TooManyAttempts):
        accounts.sign_in("sample", PASSWORD)
    accounts.now[0] = 301
    assert accounts.sign_in("sample", PASSWORD)


def test_limit_message(http, monkeypatch):
    monkeypatch.setattr("app.auth.MAX_FAILURES", 0)
    response = sign_in(http)
    assert response.status_code == 429 and "5 minutes" in response.json()["detail"]


def test_set_login_creates_then_resets(tmp_path, quick_hash, monkeypatch):
    monkeypatch.setattr(set_login, "load_settings", lambda: Settings(data_dir=tmp_path))

    def run(username, *passwords):
        answers = iter(passwords)
        monkeypatch.setattr("builtins.input", lambda prompt: username)
        monkeypatch.setattr(set_login, "getpass", lambda prompt: next(answers))
        return set_login.main()

    assert run("", PASSWORD, PASSWORD) == 1
    assert run("owner", "short") == 1
    assert run("owner", PASSWORD, "a different one") == 1
    assert run("owner", PASSWORD, PASSWORD) == 0
    assert run("someone-else", PASSWORD, PASSWORD) == 1
    assert run("owner", "a-new-sample-password", "a-new-sample-password") == 0
    accounts = Accounts(Database(Settings(data_dir=tmp_path).database))
    assert accounts.sign_in("owner", "a-new-sample-password")


def test_state_uses_the_configured_folder(tmp_path, monkeypatch):
    monkeypatch.undo()  # use the real get_state
    monkeypatch.setenv("STASH_MATCH_DATA", str(tmp_path / "configured"))
    main.get_state.cache_clear()
    assert not main.get_state().accounts.exist()
    assert (tmp_path / "configured" / "stash.db").exists()
    main.get_state.cache_clear()
