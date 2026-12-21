"""Validate the four stores before opening the desktop for writes."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from collections.abc import Iterator

from .snapshot import DATABASES, validate_companions
from .history.restore import prepare_history
from .history.schema import SCHEMA_VERSION
from .tasks.task_dao import TaskDao
from .history.history_dao import HistoryDao
from .ai.chat_dao import AiChatDao
from .settings.settings_dao import SettingsDao

LIMITS = dict(zip(DATABASES, (0, SCHEMA_VERSION, 0, 0), strict=True))


@contextmanager
def library_lock(root: Path) -> Iterator[None]:
    lock = root / ".library.lock"
    if lock.is_symlink():
        raise ValueError("Invalid library lock")
    with closing(sqlite3.connect(lock, timeout=0)) as db:
        db.execute("BEGIN EXCLUSIVE")
        yield


def inspect_work(work: Path) -> dict[str, int]:
    versions = {}
    for name, limit in LIMITS.items():
        file = work / name
        if file.is_symlink():
            raise ValueError(f"Invalid database link: {name}")
        if not file.exists():
            continue
        if not file.stat().st_size:
            raise ValueError(f"Empty database: {name}")
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > limit or version < 0:
                raise ValueError(f"Unsupported database version: {name} v{version}")
            if name == "history.db":
                if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("History integrity check failed")
                db.execute("SELECT id,jianpu_text FROM history_batch LIMIT 0")
            if name == "ai_chat.db":
                db.execute("SELECT session_id FROM ai_chat_message LIMIT 0")
            versions[name] = version
    validate_companions(work)
    return versions


def upgrade_work(work: Path) -> None:
    versions = inspect_work(work)
    if "history.db" in versions:
        prepare_history(work / "history.db")
    HistoryDao(work / "history.db")
    SettingsDao(work / "settings.db")
    AiChatDao(work / "ai_chat.db")
    TaskDao(work / "tasks.db")
    inspect_work(work)


def count_history(work: Path) -> int:
    history = work / "history.db"
    if not history.exists():
        return 0
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT count(*) FROM history_batch").fetchone()[0]


DatabaseError = sqlite3.DatabaseError
