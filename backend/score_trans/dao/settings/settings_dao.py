from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path

from ...models.common.paths import LEGACY_WORK_DIR, USER_WORK_DIR
from ...models.settings.snapshot import SettingsSnapshot
from ..storage import migrate_legacy_sqlite

DEFAULT_DB_PATH = USER_WORK_DIR / "settings.db"
LEGACY_DB_PATH = LEGACY_WORK_DIR / "settings.db"

TABLE_NAME = "settings"


class SettingsDao:
    _instance: "SettingsDao | None" = None

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        defaults: Mapping[str, str] | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.defaults = dict(defaults or {})
        if db_path is None:
            migrate_legacy_sqlite(self.db_path, LEGACY_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @classmethod
    def default(
        cls,
        defaults: Mapping[str, str] | None = None,
    ) -> "SettingsDao":
        if cls._instance is None:
            cls._instance = cls(defaults=defaults)
        elif defaults and any(
            cls._instance.defaults.get(key) != value for key, value in defaults.items()
        ):
            cls._instance.ensure_defaults(defaults)
        return cls._instance

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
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
    def _insert_defaults(conn: sqlite3.Connection, defaults: Mapping[str, str]) -> None:
        conn.executemany(
            f"INSERT OR IGNORE INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
            defaults.items(),
        )

    def ensure_defaults(self, defaults: Mapping[str, str]) -> None:
        with self._connect() as conn:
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
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT value FROM {TABLE_NAME} WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO {TABLE_NAME} (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()

    def get_all(self) -> SettingsSnapshot:
        with closing(self._connect()) as conn:
            return self._read(conn)
