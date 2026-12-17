import hashlib

import pytest

from app import main


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """A fresh database for every test, so none can touch the real one."""
    fresh = main.State(tmp_path / "data" / "stash.db")
    monkeypatch.setattr(main, "get_state", lambda: fresh)
    return fresh


@pytest.fixture
def quick_hash(monkeypatch):
    """Cheaper password hashing for tests that aren't about passwords."""
    real = hashlib.scrypt
    cheap = {"n": 2, "r": 1, "p": 1}
    monkeypatch.setattr("app.auth.hashlib.scrypt", lambda pw, *, salt, **_: real(pw, salt=salt, **cheap))
