"""The local SQLite file holding accounts, sessions, past searches and typed-in fibers."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    email TEXT COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    searched_at TEXT NOT NULL,
    search TEXT NOT NULL,
    match_count INTEGER NOT NULL,
    results TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS searches_by_user ON searches (user_id, id);
CREATE TABLE IF NOT EXISTS marks (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    pattern_id INTEGER NOT NULL,
    mark TEXT NOT NULL CHECK (mark IN ('liked', 'removed')),
    marked_at TEXT NOT NULL,
    PRIMARY KEY (user_id, pattern_id)
);
CREATE TABLE IF NOT EXISTS fibers (
    name TEXT PRIMARY KEY,
    added_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.executescript(SCHEMA)
            _upgrade(db)

    @contextmanager
    def open(self) -> Iterator[sqlite3.Connection]:
        """A connection per use, because requests run on different threads.

        Commits at the end, or rolls back if there was an error.
        """
        with closing(sqlite3.connect(self._path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db


def _upgrade(db: sqlite3.Connection) -> None:
    """Bring a database from an earlier version up to date."""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "email" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN email TEXT COLLATE NOCASE")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_by_email ON users (email)")


def now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
