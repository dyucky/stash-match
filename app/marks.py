"""Patterns each account has liked or removed from its results."""

from __future__ import annotations

from typing import Literal

from .db import Database, now_text

Mark = Literal["liked", "removed"]


class Marks:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, user_id: int) -> dict[str, list[int]]:
        """Pattern ids by mark, most recently marked first."""
        found: dict[str, list[int]] = {"liked": [], "removed": []}
        with self._db.open() as db:
            rows = db.execute(
                "SELECT pattern_id, mark FROM marks WHERE user_id = ? ORDER BY marked_at DESC, rowid DESC",
                (user_id,),
            )
            for row in rows:
                found[row["mark"]].append(row["pattern_id"])
        return found

    def set(self, user_id: int, pattern_id: int, mark: Mark | None) -> None:
        """Like or remove a pattern, or with None, clear whichever it had."""
        with self._db.open() as db:
            if mark is None:
                db.execute(
                    "DELETE FROM marks WHERE user_id = ? AND pattern_id = ?", (user_id, pattern_id)
                )
            else:
                db.execute(
                    "INSERT INTO marks (user_id, pattern_id, mark, marked_at) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT (user_id, pattern_id) DO UPDATE"
                    " SET mark = excluded.mark, marked_at = excluded.marked_at",
                    (user_id, pattern_id, mark, now_text()),
                )
