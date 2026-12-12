from __future__ import annotations

import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.models.common.errors import AITranscriptionError
from score_trans.services.ai.chat_service import AiChatService
from score_trans.services.ai.core import prompts as prompt_config
from score_trans.services.ai.transcription import (
    previous_page_context,
)


def test_disabled_chat_suppresses_inline_thinking_in_stream_reply(
    tmp_path: Path,
) -> None:
    class Provider:
        def stream_chat(self, messages, *, enable_thinking=None):
            assert enable_thinking is False
            yield "正文开头<think>内嵌<think>嵌套</think>思考</think>\n\n正文结尾"

    service = AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=Provider(),  # type: ignore[arg-type]
    )
    events = list(service.stream_message("检查一下", enable_thinking=False))
    message = next(payload for event, payload in events if event == "message")
    assert message.content == "正文开头正文结尾"


def test_disabled_chat_does_not_save_a_reply_without_an_answer(tmp_path: Path) -> None:
    class Provider:
        def chat(self, messages, *, enable_thinking=None):
            return "<think>上游仍返回思考</think>\n\n"

        def stream_chat(self, messages, *, enable_thinking=None):
            yield self.chat(messages, enable_thinking=enable_thinking)

    service = AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=Provider(),  # type: ignore[arg-type]
    )
    session = service.create_session()
    with pytest.raises(AITranscriptionError, match="模型未返回正文"):
        list(
            service.stream_message("检查", session_id=session.id, enable_thinking=False)
        )
    assert service.get_messages(session.id) == []


def test_ai_chat_stream_failure_does_not_persist_orphan_user_message(
    tmp_path: Path,
) -> None:
    class FailingStreamChatProvider:
        def chat(self, messages, *, enable_thinking=None) -> str:
            return ""

        def stream_chat(self, messages, *, enable_thinking=None):
            yield "已生成一部分"
            raise RuntimeError("provider disconnected")

    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("assistant_api_key", "test-key")
    dao = AiChatDao(tmp_path / "ai_chat.db")
    service = AiChatService(
        dao=dao,
        settings=settings,
        provider=FailingStreamChatProvider(),  # type: ignore[arg-type]
    )
    stream = service.stream_message("这条消息不能成为孤立记录")

    event, session_id = next(stream)
    assert event == "session"
    assert next(stream) == ("delta", "已生成一部分")
    with pytest.raises(AITranscriptionError, match="provider disconnected"):
        next(stream)

    assert isinstance(session_id, str)
    assert dao.list_messages(session_id) == []


def test_ai_chat_stream_start_failure_does_not_persist_orphan_user_message(
    tmp_path: Path,
) -> None:
    class FailingChatProvider:
        def chat(self, messages, *, enable_thinking=None) -> str:
            raise RuntimeError("provider unavailable")

        def stream_chat(self, messages, *, enable_thinking=None):
            raise RuntimeError("provider unavailable")

    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("assistant_api_key", "test-key")
    dao = AiChatDao(tmp_path / "ai_chat.db")
    service = AiChatService(
        dao=dao,
        settings=settings,
        provider=FailingChatProvider(),  # type: ignore[arg-type]
    )
    session = service.create_session("保留标题")

    with pytest.raises(AITranscriptionError, match="provider unavailable"):
        list(service.stream_message("不要落库", session_id=session.id))

    assert dao.list_messages(session.id) == []
    assert dao.get_session(session.id).title == "保留标题"


def test_ai_chat_exchange_is_committed_atomically(tmp_path: Path) -> None:
    dao = AiChatDao(tmp_path / "ai_chat.db")
    session = dao.create_session("session-1")
    with sqlite3.connect(dao.db_path) as conn:
        conn.execute(
            """
            CREATE TRIGGER reject_assistant_message
            BEFORE INSERT ON ai_chat_message
            WHEN NEW.role = 'assistant'
            BEGIN
                SELECT RAISE(ABORT, 'assistant rejected');
            END
            """
        )

    with pytest.raises(sqlite3.IntegrityError, match="assistant rejected"):
        dao.add_exchange(
            session.id,
            user_content="用户消息",
            assistant_content="助手消息",
            title_if_empty="首轮标题",
        )

    assert dao.list_messages(session.id) == []
    assert dao.get_session(session.id).title == "新对话"


def test_chat_reopens_only_committed_turns_in_message_order(tmp_path: Path) -> None:
    path = tmp_path / "ai_chat.db"
    dao = AiChatDao(path)
    session = dao.create_session("reopen")
    for number in range(2):
        dao.add_exchange(
            session.id, user_content=f"问{number}", assistant_content=f"答{number}"
        )
    messages = AiChatDao(path).list_messages(session.id)
    assert [(item.role, item.content) for item in messages] == [
        ("user", "问0"),
        ("assistant", "答0"),
        ("user", "问1"),
        ("assistant", "答1"),
    ]


def test_ai_chat_connections_enable_wal_and_busy_timeout(tmp_path: Path) -> None:
    dao = AiChatDao(tmp_path / "ai_chat.db")

    with dao._connect() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

    assert str(journal_mode).lower() == "wal"
    assert busy_timeout == 5000


def test_ai_chat_write_waits_for_a_short_database_lock(
    tmp_path: Path,
    monkeypatch,
) -> None:
    dao = AiChatDao(tmp_path / "ai_chat.db")
    session = dao.create_session("session-lock")
    real_connect = sqlite3.connect

    def connect_without_default_wait(*args, **kwargs):
        kwargs["timeout"] = 0
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(
        "score_trans.dao.ai.chat_dao.sqlite3.connect",
        connect_without_default_wait,
    )

    lock_conn = real_connect(dao.db_path, timeout=0)
    try:
        lock_conn.execute("BEGIN IMMEDIATE")
        lock_conn.execute(
            "UPDATE ai_chat_session SET title = title WHERE id = ?",
            (session.id,),
        )
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                dao.add_exchange,
                session.id,
                user_content="等待短暂写锁",
                assistant_content="已提交",
            )
            time.sleep(0.05)
            assert not future.done()
            lock_conn.commit()
            message, reply = future.result(timeout=2)
    finally:
        lock_conn.close()

    assert message.content == "等待短暂写锁"
    assert reply.content == "已提交"


def test_previous_page_context_carries_tail_and_continuation_rule() -> None:
    text = (
        '// @page 1 name="p1.png"\n// @part 1 name="P"\n1=C\n4/4\n'
        "q7, q0 2 q1 q0 2 |\n{1.} q1 q0 q0 q1 q#4 q0 [3+1] |\n"
    )
    context = previous_page_context(text)

    assert "// @page" not in context
    assert "// @part" not in context
    assert context.count("{1.}") == 1  # 只出现在上一页尾巴里
    assert "不要写 {N.}" in context
    assert "括号左端没有印刷数字" in context


def test_prompt_tells_the_model_not_to_restart_a_continuation_house() -> None:
    prompt = prompt_config.build_jianpu_prompt(
        target_key="D",
        title=None,
        page_index=1,
        extra_prompt=None,
    )

    assert "续接的那一段括号左端没有印刷数字" in prompt
    assert "不要新写 {N.}" in prompt
