"""历史库只接受当前结构。未知版本留在原处，避免启动时隐式改写用户数据。"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 19


def initialize_schema(conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if (
        version
        or conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1"
        ).fetchone()
    ):
        raise RuntimeError(
            f"Unsupported history database schema {version}, expected {SCHEMA_VERSION}"
        )
    _create_tables(conn)
    _ensure_indexes(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _create_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE history_batch (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            page_count INTEGER NOT NULL DEFAULT 0,
            jianpu_text TEXT NOT NULL DEFAULT '',
            manual_jianpu_id TEXT,
            pending_jianpu_page_ids TEXT NOT NULL DEFAULT '[]',
            render_page_file_ids TEXT NOT NULL DEFAULT '[]',
            render_page_ocr_texts TEXT NOT NULL DEFAULT '[]',
            render_output_stale INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'completed'
            ,engine_version TEXT NOT NULL DEFAULT ''
            ,document_revision TEXT NOT NULL DEFAULT ''
            ,render_layout_key TEXT NOT NULL DEFAULT ''
            ,render_layout_override TEXT DEFAULT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE history_page (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER NOT NULL REFERENCES history_batch(id) ON DELETE CASCADE,
            display_name TEXT,
            input_file_name TEXT NOT NULL DEFAULT '',
            input_file_id TEXT NOT NULL DEFAULT '',
            source_document_file_id TEXT NOT NULL DEFAULT '',
            source_document_name TEXT NOT NULL DEFAULT '',
            source_page_index INTEGER NOT NULL DEFAULT -1,
            source_rotation INTEGER NOT NULL DEFAULT 0,
            task_id TEXT NOT NULL DEFAULT '',
            musicxml_file_id TEXT NOT NULL DEFAULT '',
            notation_options TEXT,
            jianpu_text TEXT NOT NULL DEFAULT '',
            ocr_text TEXT NOT NULL DEFAULT '',
            text_attachments TEXT NOT NULL DEFAULT '[]',
            svg_file_id TEXT NOT NULL DEFAULT '',
            overlay_svg_file_id TEXT NOT NULL DEFAULT '',
            overlay_file_id TEXT NOT NULL DEFAULT '',
            source_map_file_id TEXT NOT NULL DEFAULT '',
            text_hash TEXT NOT NULL DEFAULT '',
            text_anchors TEXT NOT NULL DEFAULT '[]',
            text_anchor_baseline_text TEXT NOT NULL DEFAULT '',
            text_anchor_baseline_anchors TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'completed',
            error_message TEXT NOT NULL DEFAULT '',
            completed_at TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0
            ,engine_version TEXT NOT NULL DEFAULT ''
            ,document_revision TEXT NOT NULL DEFAULT ''
            ,omr_file_id TEXT NOT NULL DEFAULT ''
            ,original_musicxml TEXT NOT NULL DEFAULT ''
            ,working_musicxml TEXT NOT NULL DEFAULT ''
            ,deleted_source_ids TEXT NOT NULL DEFAULT '[]'
            ,recognition_candidate_selections TEXT NOT NULL DEFAULT '{}'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE history_jianpu_snapshot (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER NOT NULL REFERENCES history_batch(id) ON DELETE CASCADE,
            jianpu_text TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'save',
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
        """
    )


def _ensure_indexes(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_history_batch_display_name "
        "ON history_batch(display_name COLLATE NOCASE)"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_history_manual_jianpu_id "
        "ON history_batch(manual_jianpu_id)"
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_history_page_batch_id_id
        ON history_page(batch_id, id)
        """
    )
