"""Accounts and sign-in.

Passwords are stored only as scrypt hashes, and session tokens only as SHA-256 hashes,
so a copy of the database doesn't let anyone sign in.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable

from .db import Database, now_text

COOKIE = "stash_match_session"
SESSION_SECONDS = 14 * 24 * 3600

# Wrong passwords allowed, from anyone, before sign-in pauses.
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 5 * 60

MIN_PASSWORD = 12

SCRYPT = {"n": 2**15, "r": 8, "p": 3, "maxmem": 64 * 1024 * 1024}


class TooManyAttempts(Exception):
    pass


def hash_password(password: str) -> str:
    """'salt:hash' in hex."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt, _, expected = stored.partition(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT)
    return hmac.compare_digest(actual, bytes.fromhex(expected))


# Checked when the username is unknown, so that takes as long as a wrong password.
NO_SUCH_USER = "00" * 16 + ":" + "00" * 64


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, db: Database, clock: Callable[[], float] = time.time) -> None:
        self._db = db
        self._clock = clock
        self._failures: list[float] = []
        self._lock = threading.Lock()

    def exist(self) -> bool:
        with self._db.open() as db:
            return db.execute("SELECT 1 FROM users").fetchone() is not None

    def create(self, username: str, password: str) -> None:
        with self._db.open() as db:
            db.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, hash_password(password), now_text()),
            )

    def create_first(self, username: str, password: str) -> bool:
        """Create the owner's account. False if any account exists.

        One statement, so two people can't both be first.
        """
        with self._db.open() as db:
            added = db.execute(
                "INSERT INTO users (username, password_hash, created_at)"
                " SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM users)",
                (username, hash_password(password), now_text()),
            )
            return added.rowcount > 0

    def reset_password(self, username: str, password: str) -> bool:
        """Change a password and sign that account out everywhere. False if unknown."""
        with self._db.open() as db:
            user = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
            if user is None:
                return False
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (hash_password(password), user["id"]),
            )
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
            return True

    def sign_in(self, username: str, password: str) -> str | None:
        """A new session token, or None if the details are wrong."""
        now = self._clock()
        with self._lock:
            self._failures = [t for t in self._failures if t > now - FAILURE_WINDOW_SECONDS]
            if len(self._failures) >= MAX_FAILURES:
                raise TooManyAttempts
            # Counted up front so parallel guesses can't slip past the limit.
            self._failures.append(now)

        with self._db.open() as db:
            user = db.execute(
                "SELECT id, password_hash FROM users WHERE username = ?", (username,)
            ).fetchone()
        if not password_matches(password, user["password_hash"] if user else NO_SUCH_USER):
            return None

        with self._lock:
            self._failures.remove(now)
        token = secrets.token_urlsafe(32)
        with self._db.open() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            db.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (_token_hash(token), user["id"], now + SESSION_SECONDS),
            )
        return token

    def user_for(self, token: str | None) -> int | None:
        """The id of the account this session belongs to, if it's still valid."""
        if not token:
            return None
        with self._db.open() as db:
            row = db.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (_token_hash(token), self._clock()),
            ).fetchone()
        return row["user_id"] if row else None

    def sign_out(self, token: str) -> None:
        with self._db.open() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
