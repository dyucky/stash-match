"""Settings from the environment, with a local .env filling in what isn't set."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    ravelry_username: str = ""
    # repr=False keeps the password out of logs and tracebacks.
    ravelry_password: str = field(default="", repr=False)
    data_dir: Path = ROOT / "data"  # the database; /data in Docker

    @property
    def database(self) -> Path:
        return self.data_dir / "stash.db"


def load_settings(env_file: Path = ROOT / ".env") -> Settings:
    load_dotenv(env_file, override=False)
    return Settings(
        ravelry_username=os.environ.get("RAVELRY_USERNAME", "").strip(),
        ravelry_password=os.environ.get("RAVELRY_PASSWORD", "").strip(),
        data_dir=Path(os.environ.get("STASH_MATCH_DATA") or ROOT / "data"),
    )
