"""用户主动切换存储目录时，读取当前四个数据库的已提交快照。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

DATABASES = ("settings.db", "history.db", "ai_chat.db", "tasks.db")


def snapshot_databases(source: Path, target: Path) -> None:
    """backup 同时读取主库和 WAL。目标库不得依赖原目录下的日志文件。"""
    for name in DATABASES:
        database = source / name
        if database.is_symlink():
            raise ValueError(f"数据库不能是符号链接: {database}")
        if not database.exists():
            continue
        if not database.is_file():
            raise ValueError(f"无效数据库: {database}")
        with (
            closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(target / name)) as dst,
        ):
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError(f"{name} 校验失败")


def validate_companions(work: Path) -> None:
    """Do not switch to a history whose companion databases cannot be opened."""
    probes = {
        "settings.db": "SELECT key, value FROM settings LIMIT 0",
        "ai_chat.db": "SELECT id, title FROM ai_chat_session LIMIT 0",
        "tasks.db": "SELECT task_id, status FROM task_state LIMIT 0",
    }
    for name, query in probes.items():
        database = work / name
        if not database.exists():
            continue
        if database.is_symlink() or not database.is_file():
            raise ValueError(f"无效数据库 / Invalid database: {database}")
        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as db:
            db.execute(query)
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError(f"{name} 校验失败")
