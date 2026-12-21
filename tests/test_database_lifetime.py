from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.dao.tasks.task_dao import TaskDao


def test_short_operations_close_connections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[sqlite3.Connection] = []
    connect = sqlite3.connect

    def track(path: str) -> sqlite3.Connection:
        conn = connect(path)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", track)
    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("test", "ok")
    assert settings.get("test") == "ok"
    assert TaskDao(tmp_path / "tasks.db").load("missing") is None
    assert AiChatDao(tmp_path / "chats.db").list_sessions() == []
    assert opened
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")
