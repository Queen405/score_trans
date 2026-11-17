from __future__ import annotations

import sqlite3
from pathlib import Path

from ...models.ai.entities import AiChatMessage, AiChatRun, AiChatSession
from ...models.common.paths import LEGACY_WORK_DIR, USER_WORK_DIR
from ..storage import migrate_legacy_sqlite

DEFAULT_DB_PATH = USER_WORK_DIR / "ai_chat.db"
LEGACY_DB_PATH = LEGACY_WORK_DIR / "ai_chat.db"


class AiChatDao:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        if db_path is None:
            migrate_legacy_sqlite(self.db_path, LEGACY_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_chat_session (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '新对话',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            self._ensure_message_schema(conn)
            self._ensure_message_run_schema(conn)
            self._ensure_run_schema(conn)
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_ai_chat_message_session_id
                ON ai_chat_message(session_id, id)
                """
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _ensure_message_schema(self, conn: sqlite3.Connection) -> None:
        row = conn.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = 'ai_chat_message'
            """
        ).fetchone()
        if row is None:
            self._create_message_table(conn)
            return

        create_sql = str(row["sql"] or "").lower()
        if "'system'" in create_sql or "check" not in create_sql:
            return

        legacy_name = "ai_chat_message_legacy_role_constraint"
        collision = conn.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table' AND name = ?
            """,
            (legacy_name,),
        ).fetchone()
        if collision is not None:
            raise RuntimeError(
                f"Cannot migrate ai_chat_message: {legacy_name} already exists"
            )

        conn.execute(f"ALTER TABLE ai_chat_message RENAME TO {legacy_name}")
        self._create_message_table(conn)
        conn.execute(
            f"""
            INSERT INTO ai_chat_message (id, session_id, role, content, created_at)
            SELECT id, session_id, role, content, created_at
            FROM {legacy_name}
            ORDER BY id
            """
        )
        conn.execute(f"DROP TABLE {legacy_name}")

    @staticmethod
    def _ensure_message_run_schema(conn: sqlite3.Connection) -> None:
        columns = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(ai_chat_message)")
        }
        if "run_id" not in columns:
            conn.execute("ALTER TABLE ai_chat_message ADD COLUMN run_id TEXT")

    @staticmethod
    def _ensure_run_schema(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_chat_run (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES ai_chat_session(id) ON DELETE CASCADE,
                client_request_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL CHECK(status IN (
                    'streaming', 'cancel_requested', 'completed',
                    'failed', 'cancelled', 'interrupted'
                )),
                user_content TEXT NOT NULL,
                assistant_content TEXT NOT NULL DEFAULT '',
                error TEXT,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                assistant_message_id INTEGER,
                context_json TEXT,
                context_truncated INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                usage_json TEXT,
                repair_count INTEGER NOT NULL DEFAULT 0,
                validation_error_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                completed_at TEXT
            )
            """
        )
        run_columns = {
            str(row["name"]) for row in conn.execute("PRAGMA table_info(ai_chat_run)")
        }
        if "assistant_message_id" not in run_columns:
            conn.execute(
                "ALTER TABLE ai_chat_run ADD COLUMN assistant_message_id INTEGER"
            )
        if "context_json" not in run_columns:
            conn.execute("ALTER TABLE ai_chat_run ADD COLUMN context_json TEXT")
        if "context_truncated" not in run_columns:
            conn.execute(
                "ALTER TABLE ai_chat_run ADD COLUMN context_truncated INTEGER NOT NULL DEFAULT 0"
            )
        if "duration_ms" not in run_columns:
            conn.execute(
                "ALTER TABLE ai_chat_run ADD COLUMN duration_ms INTEGER NOT NULL DEFAULT 0"
            )
        if "usage_json" not in run_columns:
            conn.execute("ALTER TABLE ai_chat_run ADD COLUMN usage_json TEXT")
        if "repair_count" not in run_columns:
            conn.execute(
                "ALTER TABLE ai_chat_run ADD COLUMN repair_count INTEGER NOT NULL DEFAULT 0"
            )
        if "validation_error_count" not in run_columns:
            conn.execute(
                "ALTER TABLE ai_chat_run ADD COLUMN validation_error_count INTEGER NOT NULL DEFAULT 0"
            )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ai_chat_run_session_status
            ON ai_chat_run(session_id, status, created_at)
            """
        )

    @staticmethod
    def _create_message_table(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE ai_chat_message (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES ai_chat_session(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('system', 'user', 'assistant')),
                content TEXT NOT NULL,
                run_id TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
            """
        )

    def list_sessions(self) -> list[AiChatSession]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_chat_session ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        return [self._row_to_session(row) for row in rows]

    def create_session(self, session_id: str, title: str = "新对话") -> AiChatSession:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO ai_chat_session (id, title) VALUES (?, ?)",
                (session_id, title.strip() or "新对话"),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM ai_chat_session WHERE id = ?", (session_id,)
            ).fetchone()
        return self._row_to_session(row)

    def get_session(self, session_id: str) -> AiChatSession | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_chat_session WHERE id = ?", (session_id,)
            ).fetchone()
        return self._row_to_session(row) if row else None

    def update_session_title(self, session_id: str, title: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_chat_session
                SET title = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (title.strip() or "新对话", session_id),
            )
            conn.commit()

    def delete_all_sessions(self) -> int:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM ai_chat_session")
            return cursor.rowcount

    def delete_session(self, session_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM ai_chat_session WHERE id = ?", (session_id,)
            )
            conn.commit()
            return cursor.rowcount > 0

    def add_message(self, session_id: str, role: str, content: str) -> AiChatMessage:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO ai_chat_message (session_id, role, content)
                VALUES (?, ?, ?)
                """,
                (session_id, role, content),
            )
            conn.execute(
                """
                UPDATE ai_chat_session
                SET updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (session_id,),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM ai_chat_message WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._row_to_message(row)

    def create_run(
        self,
        run_id: str,
        session_id: str,
        *,
        client_request_id: str,
        user_content: str,
        provider: str,
        model: str,
        owner_id: str,
        title_if_empty: str,
        context_json: str | None = None,
        context_truncated: bool = False,
    ) -> AiChatRun:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_chat_run (
                    id, session_id, client_request_id, status, user_content,
                    provider, model, owner_id, context_json, context_truncated
                ) VALUES (?, ?, ?, 'streaming', ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    session_id,
                    client_request_id,
                    user_content,
                    provider,
                    model,
                    owner_id,
                    context_json,
                    int(context_truncated),
                ),
            )
            has_messages = conn.execute(
                "SELECT 1 FROM ai_chat_message WHERE session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            if has_messages is None:
                conn.execute(
                    """
                    UPDATE ai_chat_session
                    SET title = ?, updated_at = datetime('now', 'localtime')
                    WHERE id = ? AND title = '新对话'
                    """,
                    (title_if_empty, session_id),
                )
            row = conn.execute(
                "SELECT * FROM ai_chat_run WHERE id = ?", (run_id,)
            ).fetchone()
        return self._row_to_run(row)

    def set_run_context_truncated(self, run_id: str, truncated: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_chat_run SET context_truncated = ?
                WHERE id = ?
                """,
                (int(truncated), run_id),
            )

    def get_run(self, run_id: str) -> AiChatRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_chat_run WHERE id = ?", (run_id,)
            ).fetchone()
        return self._row_to_run(row) if row else None

    def get_run_by_client_request(self, client_request_id: str) -> AiChatRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_chat_run WHERE client_request_id = ?",
                (client_request_id,),
            ).fetchone()
        return self._row_to_run(row) if row else None

    def list_runs(
        self,
        *,
        session_id: str | None = None,
        active_only: bool = False,
        limit: int = 100,
    ) -> list[AiChatRun]:
        clauses: list[str] = []
        params: list[object] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if active_only:
            clauses.append("status IN ('streaming', 'cancel_requested')")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 500)))
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM ai_chat_run {where}
                ORDER BY created_at DESC, rowid DESC LIMIT ?
                """,
                params,
            ).fetchall()
        return [self._row_to_run(row) for row in rows]

    def update_run_content(self, run_id: str, assistant_content: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_chat_run
                SET assistant_content = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ? AND status IN ('streaming', 'cancel_requested')
                """,
                (assistant_content, run_id),
            )

    def request_run_cancellation(self, run_id: str) -> AiChatRun | None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_chat_run
                SET status = 'cancel_requested', updated_at = datetime('now', 'localtime')
                WHERE id = ? AND status = 'streaming'
                """,
                (run_id,),
            )
            row = conn.execute(
                "SELECT * FROM ai_chat_run WHERE id = ?", (run_id,)
            ).fetchone()
        return self._row_to_run(row) if row else None

    def add_exchange(
        self,
        session_id: str,
        *,
        user_content: str,
        assistant_content: str,
        title_if_empty: str | None = None,
    ) -> tuple[AiChatMessage, AiChatMessage]:
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                user_message, assistant_message = self._insert_exchange(
                    conn,
                    session_id,
                    user_content=user_content,
                    assistant_content=assistant_content,
                    title_if_empty=title_if_empty,
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return user_message, assistant_message

    def _insert_exchange(
        self,
        conn: sqlite3.Connection,
        session_id: str,
        *,
        user_content: str,
        assistant_content: str,
        title_if_empty: str | None,
        run_id: str | None = None,
    ) -> tuple[AiChatMessage, AiChatMessage]:
        was_empty = (
            conn.execute(
                "SELECT 1 FROM ai_chat_message WHERE session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            is None
        )
        user_cursor = conn.execute(
            """
            INSERT INTO ai_chat_message (session_id, role, content, run_id)
            VALUES (?, 'user', ?, ?)
            """,
            (session_id, user_content, run_id),
        )
        assistant_cursor = conn.execute(
            """
            INSERT INTO ai_chat_message (session_id, role, content, run_id)
            VALUES (?, 'assistant', ?, ?)
            """,
            (session_id, assistant_content, run_id),
        )
        if was_empty and title_if_empty:
            conn.execute(
                """
                UPDATE ai_chat_session
                SET title = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (title_if_empty.strip() or "新对话", session_id),
            )
        else:
            conn.execute(
                """
                UPDATE ai_chat_session
                SET updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (session_id,),
            )
        user_row = conn.execute(
            "SELECT * FROM ai_chat_message WHERE id = ?", (user_cursor.lastrowid,)
        ).fetchone()
        assistant_row = conn.execute(
            "SELECT * FROM ai_chat_message WHERE id = ?", (assistant_cursor.lastrowid,)
        ).fetchone()
        return self._row_to_message(user_row), self._row_to_message(assistant_row)

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        assistant_content: str,
        error: str | None = None,
        duration_ms: int = 0,
        usage_json: str | None = None,
        repair_count: int = 0,
        validation_error_count: int = 0,
    ) -> tuple[AiChatRun, AiChatMessage | None, list[AiChatMessage]]:
        if status not in {"completed", "failed", "cancelled", "interrupted"}:
            raise ValueError(f"Invalid terminal AI run status: {status}")
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM ai_chat_run WHERE id = ?", (run_id,)
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"AI 生成任务不存在：{run_id}")
                current = self._row_to_run(row)
                if current.status not in {"streaming", "cancel_requested"}:
                    messages = conn.execute(
                        "SELECT * FROM ai_chat_message WHERE session_id = ? ORDER BY id",
                        (current.session_id,),
                    ).fetchall()
                    return (
                        current,
                        None,
                        [self._row_to_message(item) for item in messages],
                    )

                assistant_message: AiChatMessage | None = None
                if status in {"completed", "cancelled"} and assistant_content.strip():
                    _, assistant_message = self._insert_exchange(
                        conn,
                        current.session_id,
                        user_content=current.user_content,
                        assistant_content=assistant_content,
                        title_if_empty=_run_title(current.user_content),
                        run_id=run_id,
                    )
                conn.execute(
                    """
                    UPDATE ai_chat_run
                    SET status = ?, assistant_content = ?, error = ?,
                        updated_at = datetime('now', 'localtime'),
                        completed_at = datetime('now', 'localtime'),
                        assistant_message_id = ?,
                        duration_ms = ?, usage_json = ?,
                        repair_count = ?, validation_error_count = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        assistant_content,
                        error,
                        assistant_message.id if assistant_message else None,
                        max(0, duration_ms),
                        usage_json,
                        max(0, repair_count),
                        max(0, validation_error_count),
                        run_id,
                    ),
                )
                updated = conn.execute(
                    "SELECT * FROM ai_chat_run WHERE id = ?", (run_id,)
                ).fetchone()
                messages = conn.execute(
                    "SELECT * FROM ai_chat_message WHERE session_id = ? ORDER BY id",
                    (current.session_id,),
                ).fetchall()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return (
            self._row_to_run(updated),
            assistant_message,
            [self._row_to_message(item) for item in messages],
        )

    def get_message(self, message_id: int) -> AiChatMessage | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_chat_message WHERE id = ?", (message_id,)
            ).fetchone()
        return self._row_to_message(row) if row else None

    def list_messages(self, session_id: str) -> list[AiChatMessage]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_chat_message WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [self._row_to_message(row) for row in rows]

    def list_messages_page(
        self,
        session_id: str,
        *,
        before_id: int | None = None,
        limit: int = 100,
    ) -> tuple[list[AiChatMessage], bool]:
        page_size = max(1, min(limit, 200))
        where = "session_id = ?"
        params: list[object] = [session_id]
        if before_id is not None:
            where += " AND id < ?"
            params.append(before_id)
        params.append(page_size + 1)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM ai_chat_message
                WHERE {where} ORDER BY id DESC LIMIT ?
                """,
                params,
            ).fetchall()
        has_more = len(rows) > page_size
        page = list(reversed(rows[:page_size]))
        return [self._row_to_message(row) for row in page], has_more

    def recent_messages(self, session_id: str, limit: int) -> list[AiChatMessage]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ai_chat_message
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, max(0, limit)),
            ).fetchall()
        return [self._row_to_message(row) for row in reversed(rows)]

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> AiChatRun:
        return AiChatRun(
            id=row["id"],
            session_id=row["session_id"],
            client_request_id=row["client_request_id"],
            status=row["status"],
            user_content=row["user_content"],
            assistant_content=row["assistant_content"],
            error=row["error"],
            provider=row["provider"],
            model=row["model"],
            owner_id=row["owner_id"],
            assistant_message_id=row["assistant_message_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
            context_json=row["context_json"],
            context_truncated=bool(row["context_truncated"]),
            duration_ms=row["duration_ms"],
            usage_json=row["usage_json"],
            repair_count=row["repair_count"],
            validation_error_count=row["validation_error_count"],
        )

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> AiChatSession:
        return AiChatSession(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> AiChatMessage:
        return AiChatMessage(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            created_at=row["created_at"],
            run_id=row["run_id"],
        )


def _run_title(message: str) -> str:
    compact = " ".join(message.split())
    if not compact:
        return "新对话"
    return compact[:18] + ("..." if len(compact) > 18 else "")
