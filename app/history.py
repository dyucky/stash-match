"""Each account's past searches and their results."""

from __future__ import annotations

import json
import sqlite3

from .db import Database, now_text


class History:
    def __init__(self, db: Database) -> None:
        self._db = db

    def save(self, user_id: int, search: dict, results: dict) -> None:
        with self._db.open() as db:
            db.execute(
                "INSERT INTO searches (user_id, searched_at, search, match_count, results)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    user_id,
                    now_text(),
                    json.dumps(search),
                    len(results["matches"]),
                    json.dumps(results),
                ),
            )

    def list(self, user_id: int, limit: int, before: int | None = None) -> list[dict]:
        """Newest first, without the results. `before` is the last id already shown."""
        with self._db.open() as db:
            rows = db.execute(
                "SELECT id, searched_at, search, match_count FROM searches"
                " WHERE user_id = ? AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                (user_id, before, before, limit),
            ).fetchall()
        return [_summary(row) for row in rows]

    def get(self, user_id: int, search_id: int) -> dict | None:
        with self._db.open() as db:
            row = db.execute(
                "SELECT * FROM searches WHERE id = ? AND user_id = ?", (search_id, user_id)
            ).fetchone()
        return {**_summary(row), "results": json.loads(row["results"])} if row else None


def _summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "searched_at": row["searched_at"],
        "search": json.loads(row["search"]),
        "match_count": row["match_count"],
    }
