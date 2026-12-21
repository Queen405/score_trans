from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path

from ...models.settings.snapshot import SettingsSnapshot
from ..layout_scale import SCALE_FIELD, SCALE_VERSION, upgraded_scale_fields


TABLE_NAME = "settings"


class SettingsDao:
    def __init__(
        self,
        db_path: str | Path,
        *,
        defaults: Mapping[str, str] | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.defaults = dict(defaults or {})
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL DEFAULT ''
                )
                """
            )
            self._insert_defaults(conn, self.defaults)

    @staticmethod
    def _upgrade_scale(conn: sqlite3.Connection) -> None:
        # 在填充安装默认值前换算一次，标记与数值共用同一事务。
        inserted = conn.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES (?, '1')",
            (SCALE_VERSION,),
        )
        if not inserted.rowcount:
            return
        values = dict(
            conn.execute("SELECT key, value FROM settings WHERE key LIKE 'jianpu_%'")
        )
        if SCALE_FIELD in values:
            conn.executemany(
                "INSERT INTO settings(value, key) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [
                    (str(value), name)
                    for name, value in upgraded_scale_fields(values).items()
                ],
            )

    @staticmethod
    def _insert_defaults(conn: sqlite3.Connection, defaults: Mapping[str, str]) -> None:
        if SCALE_FIELD in defaults:
            SettingsDao._upgrade_scale(conn)
        conn.executemany(
            f"INSERT OR IGNORE INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
            defaults.items(),
        )

    def ensure_defaults(self, defaults: Mapping[str, str]) -> None:
        with closing(self._connect()) as conn, conn:
            self._insert_defaults(conn, defaults)
        self.defaults.update(defaults)

    @staticmethod
    def _read(conn: sqlite3.Connection) -> SettingsSnapshot:
        rows = conn.execute(f"SELECT key, value FROM {TABLE_NAME}")
        return SettingsSnapshot((row["key"], row["value"]) for row in rows)

    @contextmanager
    def edit(self) -> Iterator[SettingsSnapshot]:
        """锁内取配置并校验完整回执。任一字段失败时整批回滚。"""
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            before = self._read(conn)
            after = SettingsSnapshot(before)
            yield after
            conn.executemany(
                f"INSERT INTO {TABLE_NAME} (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ((k, v) for k, v in after.items() if before.get(k) != v),
            )

    def get(self, key: str, default: str = "") -> str:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                f"SELECT value FROM {TABLE_NAME} WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                f"INSERT INTO {TABLE_NAME} (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()

    def get_all(self) -> SettingsSnapshot:
        with closing(self._connect()) as conn:
            return self._read(conn)
