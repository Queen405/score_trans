"""Explicitly opening a selected Score Trans directory, before normal startup."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .schema import SCHEMA_VERSION, _ensure_indexes, initialize_schema

# The 1.1.1 database (v12) already has the music, original XML and anchors.
# Only add metadata introduced since that release. Never regenerate score text.
_ADDITIONS = {
    "history_batch": {
        "display_name": "TEXT",
        "render_layout_override": "TEXT",
        "manual_jianpu_id": "TEXT",
        "pending_jianpu_page_ids": "TEXT NOT NULL DEFAULT '[]'",
    },
    "history_page": {
        "display_name": "TEXT",
        "notation_options": "TEXT",
        "issues_json": "TEXT",
    },
    "history_jianpu_snapshot": {},
}


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _check_schema(db: sqlite3.Connection, version: int) -> None:
    if not 12 <= version <= SCHEMA_VERSION:
        raise ValueError(
            f"不支持的历史数据库版本 / Unsupported history schema: {version}"
        )
    with closing(sqlite3.connect(":memory:")) as reference:
        initialize_schema(reference)
        for table, additions in _ADDITIONS.items():
            missing = _columns(reference, table) - _columns(db, table)
            if version < SCHEMA_VERSION:
                missing -= additions.keys()
            if missing:
                raise ValueError(f"历史库结构不完整 / Incomplete database: {table}")
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("历史库校验失败 / History integrity check failed")


def _upgrade(db: sqlite3.Connection) -> None:
    for table, additions in _ADDITIONS.items():
        existing = _columns(db, table)
        for column, definition in additions.items():
            if column not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    _ensure_indexes(db)
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def prepare_history(path: Path) -> None:
    """Keep a verified pre-upgrade snapshot. A newer or unrelated DB is never changed."""
    if not path.is_file() or path.is_symlink():
        raise ValueError(
            f"请选择包含 work/history.db 的数据目录 / Missing history: {path}"
        )
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        _check_schema(db, version)
        if version == SCHEMA_VERSION:
            return
        backup = path.with_name(f"history.before-switch-{uuid4().hex}.bak")
        with (
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader,
            closing(sqlite3.connect(backup)) as snapshot,
        ):
            reader.backup(snapshot)
            snapshot.execute("PRAGMA journal_mode = DELETE")
            _check_schema(snapshot, version)
        _upgrade(db)
