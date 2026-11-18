from __future__ import annotations

import json
from pathlib import Path

from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.models.ai.schemas import AiWorkbenchContext
from score_trans.services.ai.chat_service import MAX_EDIT_REPAIR_ROUNDS, AiChatService
from score_trans.services.ai.edit_review import review_assistant_edit

BASE = "1=C\n4/4\n[1+3+5] |"
INVALID = "```jianpu\n1=C\n4/4\n[1,3,5] |\n```"
VALID = "```jianpu\n1=C\n4/4\n[1+3+5] 2 3 4 |\n```"


def context() -> AiWorkbenchContext:
    return AiWorkbenchContext(jianpu_text=BASE, text_hash="base-hash")


def service_for(tmp_path: Path, provider) -> AiChatService:
    return AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=provider,
    )


def test_stream_agent_repairs_invalid_edit_and_replaces_response(tmp_path: Path) -> None:
    class RepairingProvider:
        def __init__(self) -> None:
            self.calls = []

        def chat(self, messages, *, enable_thinking=None) -> str:
            return VALID

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls.append(messages)
            yield INVALID if len(self.calls) == 1 else VALID

    provider = RepairingProvider()
    service = service_for(tmp_path, provider)

    events = list(service.stream_message("修复和弦", context=context()))

    assert len(provider.calls) == 2
    assert any(event == "status" for event, _ in events)
    assert any(event == "replace" for event, _ in events)
    run = next(payload for event, payload in reversed(events) if event == "run")
    assert run.repair_count == 1
    assert run.validation_error_count == 0
    messages = service.get_messages(run.session_id)
    assert messages[-1].content == VALID
    repair_messages = provider.calls[1]
    assert repair_messages[-2]["content"] == INVALID
    assert "真实语法校验" in repair_messages[-1]["content"]
    assert "诊断" in repair_messages[-1]["content"]


def test_nonstream_agent_repairs_and_aggregates_usage(tmp_path: Path) -> None:
    class RepairingProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.last_usage = None

        def chat(self, messages, *, enable_thinking=None) -> str:
            self.calls += 1
            self.last_usage = {"total_tokens": 10}
            return INVALID if self.calls == 1 else VALID

        def stream_chat(self, messages, *, enable_thinking=None):
            yield VALID

    provider = RepairingProvider()
    service = service_for(tmp_path, provider)

    _, _, _, run = service.send_message("修复和弦", context=context())

    assert provider.calls == 2
    assert run.repair_count == 1
    assert json.loads(run.usage_json)["total_tokens"] == 20


def test_agent_repair_is_bounded_and_keeps_invalid_proposal_for_review(
    tmp_path: Path,
) -> None:
    class AlwaysInvalidProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, *, enable_thinking=None) -> str:
            return INVALID

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls += 1
            yield INVALID

    provider = AlwaysInvalidProvider()
    service = service_for(tmp_path, provider)

    events = list(service.stream_message("修复和弦", context=context()))

    assert provider.calls == MAX_EDIT_REPAIR_ROUNDS + 1
    run = next(payload for event, payload in reversed(events) if event == "run")
    assert run.repair_count == MAX_EDIT_REPAIR_ROUNDS
    assert run.validation_error_count > 0
    assert service.get_messages(run.session_id)[-1].content == INVALID


def test_agent_repair_without_replacement_keeps_unresolved_error_count(
    tmp_path: Path,
) -> None:
    class RefusingRepairProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, *, enable_thinking=None) -> str:
            self.calls += 1
            return INVALID if self.calls == 1 else "无法安全生成修改，请先确认原谱。"

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls += 1
            yield INVALID if self.calls == 1 else "无法安全生成修改，请先确认原谱。"

    stream_service = service_for(tmp_path / "stream", RefusingRepairProvider())
    events = list(stream_service.stream_message("修复和弦", context=context()))
    stream_run = next(payload for event, payload in reversed(events) if event == "run")

    assert stream_run.repair_count == 1
    assert stream_run.validation_error_count > 0
    assert "无法安全生成修改" in stream_run.assistant_content

    nonstream_service = service_for(tmp_path / "nonstream", RefusingRepairProvider())
    _, _, _, nonstream_run = nonstream_service.send_message("修复和弦", context=context())

    assert nonstream_run.repair_count == 1
    assert nonstream_run.validation_error_count == stream_run.validation_error_count
    assert "无法安全生成修改" in nonstream_run.assistant_content


def test_existing_errors_do_not_trigger_repair_for_ordinary_edit(tmp_path: Path) -> None:
    class ExistingErrorProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, *, enable_thinking=None) -> str:
            self.calls += 1
            return INVALID if self.calls == 1 else VALID

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls += 1
            yield INVALID if self.calls == 1 else VALID

    existing = AiWorkbenchContext(
        jianpu_text="1=C" + chr(10) + "4/4" + chr(10) + "[1,3,5] |",
        text_hash="invalid-base",
    )
    ordinary_service = service_for(tmp_path / "ordinary", ExistingErrorProvider())
    _, _, _, ordinary_run = ordinary_service.send_message("只改其他位置", context=existing)

    assert ordinary_run.repair_count == 0
    assert ordinary_run.validation_error_count > 0
    assert ordinary_run.assistant_content == INVALID

    fixing = existing.model_copy(update={"fix_existing_errors": True})
    fixing_service = service_for(tmp_path / "fixing", ExistingErrorProvider())
    events = list(fixing_service.stream_message("修复当前页", context=fixing))
    fixing_run = next(payload for event, payload in reversed(events) if event == "run")

    assert fixing_run.repair_count == 1
    assert fixing_run.validation_error_count == 0
    assert fixing_run.assistant_content == VALID


def test_agent_cancel_prevents_starting_another_repair_round(tmp_path: Path) -> None:
    class InvalidProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, *, enable_thinking=None) -> str:
            return INVALID

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls += 1
            yield INVALID

    provider = InvalidProvider()
    service = service_for(tmp_path, provider)
    stream = service.stream_message("修复和弦", context=context())
    for event, _ in stream:
        if event == "status":
            break
    service.cancel_run(service.list_runs(active_only=True)[0].id)

    list(stream)

    assert provider.calls == 1
    assert service.list_runs()[0].status == "cancelled"


def test_full_page_review_preserves_source_terminal_newline(tmp_path: Path) -> None:
    class NewlineProvider:
        def chat(self, messages, *, enable_thinking=None) -> str:
            return VALID

        def stream_chat(self, messages, *, enable_thinking=None):
            yield VALID.replace(chr(10), chr(13) + chr(10))

    service = service_for(tmp_path, NewlineProvider())
    events = list(service.stream_message(
        "修改",
        context=AiWorkbenchContext(
            jianpu_text=BASE + chr(10), text_hash="newline-base"
        ),
    ))
    run = next(payload for event, payload in reversed(events) if event == "run")
    review = review_assistant_edit(run.assistant_content, run)

    assert review is not None
    assert review.proposed_text.endswith(chr(10))
    assert chr(13) not in review.proposed_text


def test_plain_explanation_does_not_trigger_agent_repair(tmp_path: Path) -> None:
    class ExplanationProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, *, enable_thinking=None) -> str:
            self.calls += 1
            return "这是语法解释，不需要修改谱面。"

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls += 1
            yield "这是语法解释，不需要修改谱面。"

    provider = ExplanationProvider()
    service = service_for(tmp_path, provider)

    service.send_message("解释和弦", context=context())

    assert provider.calls == 1
    assert service.list_runs()[0].repair_count == 0
