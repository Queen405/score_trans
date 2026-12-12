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
        if not database.is_file():
            continue
        with (
            closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(target / name)) as dst,
        ):
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError(f"{name} 校验失败")
