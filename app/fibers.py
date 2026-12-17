"""Fiber names people have typed in that found patterns, offered in the fiber lists."""

from __future__ import annotations

from .db import Database, now_text


class SavedFibers:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self) -> list[str]:
        with self._db.open() as db:
            return [row["name"] for row in db.execute("SELECT name FROM fibers ORDER BY name")]

    def add(self, name: str) -> None:
        with self._db.open() as db:
            db.execute(
                "INSERT OR IGNORE INTO fibers (name, added_at) VALUES (?, ?)", (name, now_text())
            )
