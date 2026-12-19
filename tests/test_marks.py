"""Liking and removing patterns from results."""

from fastapi.testclient import TestClient

from app import main
from app.auth import COOKIE

PASSWORD = "sample-password-for-tests"


def client(state, username):
    state.accounts.create(username, PASSWORD)
    return TestClient(main.app, cookies={COOKIE: state.accounts.sign_in(username, PASSWORD)})


def mark(http, pattern_id, value):
    return http.put(f"/api/marks/{pattern_id}", json={"mark": value})


def test_likes_and_removals_are_saved_per_account(state, quick_hash):
    me, other = client(state, "me"), client(state, "other")
    assert me.get("/api/marks").json() == {"liked": [], "removed": []}
    for pattern_id, value in [(1, "liked"), (2, "removed"), (3, "liked")]:
        assert mark(me, pattern_id, value).status_code == 204
    assert me.get("/api/marks").json() == {"liked": [3, 1], "removed": [2]}  # newest like first
    assert other.get("/api/marks").json() == {"liked": [], "removed": []}


def test_a_mark_can_be_changed_or_cleared(state, quick_hash):
    me = client(state, "me")
    mark(me, 1, "liked")
    mark(me, 1, "removed")
    assert me.get("/api/marks").json() == {"liked": [], "removed": [1]}
    mark(me, 1, None)
    assert me.get("/api/marks").json() == {"liked": [], "removed": []}


def test_marks_need_sign_in_and_a_known_mark(state, quick_hash):
    me = client(state, "me")
    assert mark(me, 1, "loved").status_code == 400
    assert mark(me, "abc", "liked").status_code in (400, 422)
    stranger = TestClient(main.app)
    assert stranger.get("/api/marks").status_code == 401
    assert mark(stranger, 1, "liked").status_code == 401
