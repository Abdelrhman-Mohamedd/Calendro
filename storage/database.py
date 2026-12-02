"""SQLite connection management and cross-platform database path resolution."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

from storage.migrations import run_migrations

DATABASE_FILENAME = "calendro.db"
APP_DIR_NAME = "calendro"


def resolve_database_path(override: Path | str | None = None) -> Path:
    """Resolve the local SQLite database path across Linux, Flatpak, and Windows."""
    if override is not None:
        return Path(override)

    env_override = os.environ.get("CALENDRO_DB_PATH")
    if env_override:
        return Path(env_override)

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base_dir = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base_dir / APP_DIR_NAME / DATABASE_FILENAME

    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    if xdg_data_home:
        base_dir = Path(xdg_data_home)
    else:
        base_dir = Path.home() / ".local" / "share"

    # Inside Flatpak, XDG_DATA_HOME is already app-scoped (~/.var/app/<app-id>/data).
    if os.environ.get("FLATPAK_ID"):
        return base_dir / DATABASE_FILENAME

    return base_dir / APP_DIR_NAME / DATABASE_FILENAME


class Database:
    """Thin lifecycle wrapper around a local SQLite connection."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._is_memory = str(path) == ":memory:"
        self.path: Path | None = None if self._is_memory else resolve_database_path(path)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

        target = ":memory:" if self._is_memory else str(self.path)
        self._conn = sqlite3.connect(target)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if not self._is_memory:
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")

        self.schema_version = run_migrations(self._conn)

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

