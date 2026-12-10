from __future__ import annotations

import math

import sqlite3
from collections.abc import Mapping
from pathlib import Path

from ...models.common.paths import LEGACY_WORK_DIR, USER_WORK_DIR
from ...models.render.layout import VERTICAL_GAP_PX_FIELDS, legacy_note_weight
from ..storage import migrate_legacy_sqlite

DEFAULT_DB_PATH = USER_WORK_DIR / "settings.db"
LEGACY_DB_PATH = LEGACY_WORK_DIR / "settings.db"

TABLE_NAME = "settings"
_OBSOLETE_KEYS = ("confirm_start_measure_number", "jianpu_note_bold")
_NEW_LAYOUT_SETTING_KEYS = frozenset(f"jianpu_{key}" for key in VERTICAL_GAP_PX_FIELDS)
_COMPACT_LAYOUT_KEYS = (
    "jianpu_content_scale_percent",
    "jianpu_system_gap_percent",
    "jianpu_short_note_gap_percent",
    "jianpu_beat_gap_percent",
    "jianpu_break_beams_at_beat",
    "jianpu_measures_per_system",
    "jianpu_margin_top_mm",
    "jianpu_margin_bottom_mm",
    "jianpu_margin_left_mm",
    "jianpu_margin_right_mm",
    "jianpu_header_gap_mm",
    "jianpu_footer_protection_mm",
    "jianpu_note_size_percent",
    "jianpu_lyric_size_percent",
    "jianpu_title_size_percent",
    "jianpu_annotation_size_percent",
    "jianpu_part_gap_percent",
    "jianpu_voice_gap_percent",
    "jianpu_lyric_line_gap_percent",
    "jianpu_lyric_note_gap_percent",
)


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
            self._migrate_old_table(conn)
            fresh = (
                conn.execute(f"SELECT 1 FROM {TABLE_NAME} LIMIT 1").fetchone() is None
            )
            self._migrate_measure_number_mode(conn)
            self._migrate_note_weight(conn)
            self._insert_defaults(conn, self.defaults, fresh=fresh)
            self._migrate_audiveris_pixel_budget(conn)
            self._migrate_compact_jianpu_layout(conn)
            self._migrate_publication_beat_groups(conn)
            self._remove_obsolete_settings(conn)
            conn.commit()

    @staticmethod
    def _insert_defaults(
        conn: sqlite3.Connection, defaults: Mapping[str, str], *, fresh: bool = False
    ) -> None:
        # Inserting px defaults on upgrade would override saved percentages.
        conn.executemany(
            f"INSERT OR IGNORE INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
            (
                (key, value)
                for key, value in defaults.items()
                if fresh or key not in _NEW_LAYOUT_SETTING_KEYS
            ),
        )

    def ensure_defaults(self, defaults: Mapping[str, str]) -> None:
        with self._connect() as conn:
            self._insert_defaults(conn, defaults)
            self._remove_obsolete_settings(conn)
            conn.commit()
        self.defaults.update(defaults)

    @staticmethod
    def _migrate_audiveris_pixel_budget(conn: sqlite3.Connection) -> None:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version >= 1:
            return
        conn.execute(
            f"UPDATE {TABLE_NAME} SET value = '20000000' "
            "WHERE key = 'audiveris_max_pixel_count' AND value = '4500000'"
        )
        conn.execute("PRAGMA user_version = 1")

    def _migrate_compact_jianpu_layout(self, conn: sqlite3.Connection) -> None:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version >= 2:
            return
        for key in _COMPACT_LAYOUT_KEYS:
            if key not in self.defaults:
                continue
            conn.execute(
                f"UPDATE {TABLE_NAME} SET value = ? WHERE key = ?",
                (self.defaults[key], key),
            )
        conn.execute("PRAGMA user_version = 2")

    def _migrate_old_table(self, conn: sqlite3.Connection) -> None:
        try:
            rows = conn.execute("SELECT key, value FROM ocr_settings").fetchall()
        except sqlite3.OperationalError:
            return
        for row in rows:
            conn.execute(
                f"INSERT OR IGNORE INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
                (row["key"], row["value"]),
            )
        conn.execute("DROP TABLE IF EXISTS ocr_settings")

    def _migrate_publication_beat_groups(self, conn: sqlite3.Connection) -> None:
        if int(conn.execute("PRAGMA user_version").fetchone()[0]) >= 3:
            return
        conn.execute(
            f"UPDATE {TABLE_NAME} SET value = '1' WHERE key = ?",
            ("jianpu_break_beams_at_beat",),
        )
        conn.execute("PRAGMA user_version = 3")

    def _migrate_measure_number_mode(self, conn: sqlite3.Connection) -> None:
        mode = conn.execute(
            f"SELECT value FROM {TABLE_NAME} WHERE key = ?", ("measure_number_mode",)
        ).fetchone()
        if mode is not None:
            return
        show = conn.execute(
            f"SELECT value FROM {TABLE_NAME} WHERE key = ?", ("show_measure_numbers",)
        ).fetchone()
        value = (
            self.defaults.get("measure_number_mode", "row_start")
            if show is None
            else "all"
        )
        if show is not None and show["value"].strip().lower() in {
            "0",
            "false",
            "no",
            "off",
            "",
        }:
            value = "none"
        conn.execute(
            f"INSERT INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
            ("measure_number_mode", value),
        )

    @staticmethod
    def _migrate_note_weight(conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            f"SELECT key, value FROM {TABLE_NAME} WHERE key IN (?, ?)",
            ("jianpu_note_font", "jianpu_note_bold"),
        )
        values = {row["key"]: row["value"] for row in rows}
        bold = values.get("jianpu_note_bold")
        if bold is None:
            return
        enabled = not bold or bold.strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
            "",
        }
        weight = legacy_note_weight(values.get("jianpu_note_font"), enabled)
        conn.execute(
            f"INSERT OR IGNORE INTO {TABLE_NAME} (key, value) VALUES (?, ?)",
            ("jianpu_note_weight", str(weight)),
        )

    @staticmethod
    def _remove_obsolete_settings(conn: sqlite3.Connection) -> None:
        placeholders = ", ".join("?" for _ in _OBSOLETE_KEYS)
        conn.execute(
            f"DELETE FROM {TABLE_NAME} WHERE key IN ({placeholders})",
            _OBSOLETE_KEYS,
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

    def get_all(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(f"SELECT key, value FROM {TABLE_NAME}").fetchall()
        return {row["key"]: row["value"] for row in rows}

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.get(key, "")
        if not value:
            return default
        return value.strip().lower() not in {"0", "false", "no", "off", ""}

    def get_float(self, key: str, default: float = 0.0) -> float:
        value = self.get(key, "")
        if not value:
            return default
        try:
            parsed = float(value)
        except ValueError:
            return default
        return parsed if math.isfinite(parsed) else default

    def get_int(self, key: str, default: int = 0) -> int:
        value = self.get(key, "")
        if not value:
            return default
        try:
            return max(0, int(value))
        except ValueError:
            return default
