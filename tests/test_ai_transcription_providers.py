from __future__ import annotations

import json
from pathlib import Path

import pytest
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.services.ai.chat_service import AiChatService
from score_trans.services.ai.providers._http import (
    chat_completion_chunks,
    chat_completions,
)


def test_ai_chat_forwards_disabled_thinking_to_provider(
    tmp_path: Path, monkeypatch
) -> None:
    class FakeChatProvider:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def chat(self, messages, *, enable_thinking=None) -> str:
            self.calls.append(
                {"messages": messages, "enable_thinking": enable_thinking}
            )
            return "直接回答"

        def stream_chat(self, messages, *, enable_thinking=None):
            self.calls.append(
                {"messages": messages, "enable_thinking": enable_thinking}
            )
            yield "直接回答"

    fake_provider = FakeChatProvider()
    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("assistant_api_key", "test-key")
    service = AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=settings,
        provider=fake_provider,  # type: ignore[arg-type]
    )

    list(service.stream_message("帮我检查", enable_thinking=False))

    assert fake_provider.calls[-1]["enable_thinking"] is False


def test_chat_completions_omits_thinking_param_until_explicitly_set(
    monkeypatch,
) -> None:
    captured_bodies = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": "ok"}}]}

    def fake_post(*args, **kwargs):
        captured_bodies.append(kwargs["json"])
        return FakeResponse()

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.post",
        fake_post,
    )

    chat_completions(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="test-model",
        messages=[{"role": "user", "content": "hi"}],
    )
    chat_completions(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="test-model",
        messages=[{"role": "user", "content": "hi"}],
        extra_body={"enable_thinking": False},
    )

    assert "extra_body" not in captured_bodies[0]
    assert "enable_thinking" not in captured_bodies[0]
    assert captured_bodies[1]["enable_thinking"] is False


def test_chat_completions_reports_empty_choices(monkeypatch) -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"choices": []}

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.post",
        lambda *args, **kwargs: FakeResponse(),
    )

    with pytest.raises(ValueError, match="choices"):
        chat_completions(
            base_url="https://example.test/v1",
            api_key="test-key",
            model="test-model",
            messages=[{"role": "user", "content": "hi"}],
        )


def test_chat_completion_chunks_ignores_usage_only_empty_choices(
    monkeypatch,
) -> None:
    class FakeStreamResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback) -> None:
            return None

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self):
            return iter(
                [
                    'data: {"choices":[],"usage":{"total_tokens":3}}',
                    'data: {"choices":[{"delta":{"content":"ok"}}]}',
                    "data: [DONE]",
                ]
            )

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.stream",
        lambda *args, **kwargs: FakeStreamResponse(),
    )

    chunks = list(
        chat_completion_chunks(
            base_url="https://example.test/v1",
            api_key="test-key",
            model="test-model",
            messages=[{"role": "user", "content": "hi"}],
        )
    )

    assert [chunk.text for chunk in chunks] == ["ok", ""]
    assert chunks[-1].finish_reason is None


def test_chat_completion_chunks_surfaces_provider_error_payload(
    monkeypatch,
) -> None:
    class FakeStreamResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback) -> None:
            return None

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self):
            return iter(['data: {"error":{"message":"quota exceeded"}}'])

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.stream",
        lambda *args, **kwargs: FakeStreamResponse(),
    )

    with pytest.raises(RuntimeError, match="quota exceeded"):
        list(
            chat_completion_chunks(
                base_url="https://example.test/v1",
                api_key="test-key",
                model="test-model",
                messages=[{"role": "user", "content": "hi"}],
            )
        )


def test_agnes_chat_provider_uses_nested_chat_template_kwargs() -> None:
    from score_trans.services.ai.providers.agnes import AgnesChatProvider

    provider = AgnesChatProvider(
        base_url="https://apihub.agnes-ai.com/v1",
        model="agnes-3.0-flash",
        api_key="test-key",
    )

    assert provider.thinking_kwargs(None) == {}
    assert provider.thinking_kwargs(True) == {
        "chat_template_kwargs": {"enable_thinking": True}
    }
    assert provider.thinking_kwargs(False) == {
        "chat_template_kwargs": {"enable_thinking": False}
    }


def test_sensenova_chat_provider_maps_thinking_to_reasoning_effort() -> None:
    from score_trans.services.ai.providers.sensenova import SenseNovaChatProvider

    provider = SenseNovaChatProvider(
        base_url="https://token.sensenova.cn/v1",
        model="sensenova-6.9-flash",
        api_key="test-key",
    )

    assert provider.thinking_kwargs(None) == {}
    assert provider.thinking_kwargs(True) == {"reasoning_effort": "max"}
    assert provider.thinking_kwargs(False) == {"reasoning_effort": "none"}


def test_stream_accepts_sensenova_reasoning_field(monkeypatch) -> None:
    class FakeStreamResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def raise_for_status(self) -> None:
            pass

        def iter_lines(self):
            return iter(
                [
                    'data: {"choices":[{"delta":{"reasoning":"one"}}]}',
                    'data: {"choices":[{"delta":{"reasoning_content":" two","reasoning":" two"}}]}',
                    'data: {"choices":[{"delta":{"content":"answer"},"finish_reason":"stop"}]}',
                    "data: [DONE]",
                ]
            )

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.stream",
        lambda *_args, **_kwargs: FakeStreamResponse(),
    )
    chunks = chat_completion_chunks(
        base_url="https://token.sensenova.cn/v1",
        api_key="test-key",
        model="sensenova-6.9-flash",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert "".join(chunk.text for chunk in chunks) == "<think>one two</think>\n\nanswer"


def test_base_chat_provider_uses_top_level_enable_thinking() -> None:
    from score_trans.services.ai.providers._chat import OpenAICompatibleChatProvider

    provider = OpenAICompatibleChatProvider(
        base_url="https://example.com/v1",
        model="test-model",
        api_key="test-key",
    )

    assert provider.thinking_kwargs(None) == {}
    assert provider.thinking_kwargs(True) == {"enable_thinking": True}
    assert provider.thinking_kwargs(False) == {"enable_thinking": False}


def test_official_vision_replaces_agnes_and_sensenova() -> None:
    from score_trans.services.ai.core.registry import available_providers

    assert "deepseek_official" in available_providers()
    assert not {"agnes", "sensenova"}.intersection(available_providers())


def test_ai_chat_stream_persists_streamed_response(tmp_path: Path) -> None:
    captured_kwargs: list[dict] = []

    class FakeChatProvider:
        def chat(self, messages, *, enable_thinking=None) -> str:
            return ""

        def stream_chat(self, messages, *, enable_thinking=None):
            captured_kwargs.append({"enable_thinking": enable_thinking})
            yield "<think>检查和弦分隔符</think>"
            yield "\n\n应改为 [1+3+5]。"

    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("assistant_api_key", "test-key")
    service = AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=settings,
        provider=FakeChatProvider(),  # type: ignore[arg-type]
    )

    events = list(service.stream_message("检查 [1,3,5]", enable_thinking=True))

    assert events[0][0] == "session"
    assert captured_kwargs[-1]["enable_thinking"] is True
    assert ("delta", "<think>检查和弦分隔符</think>") in events
    assert events[-1][0] == "messages"
    messages = events[-1][1]
    assert not isinstance(messages, str)
    assert messages[-1].role == "assistant"
    assert "[1+3+5]" in messages[-1].content


def test_disabled_sensenova_stream_only_emits_and_saves_the_answer(
    tmp_path: Path, monkeypatch
) -> None:
    from score_trans.services.ai.providers.sensenova import SenseNovaChatProvider

    request_bodies = []
    deltas = [
        {"reasoning_content": "<think>结构化思考"},
        {"content": "7 < 8；"},
        {"content": "<TH"},
        {"content": "INK>内嵌思考"},
        {"content": "</thi"},
        {"content": "nk>\r\n"},
        {"content": "\r"},
        {"content": "\n已检查。"},
    ]

    class FakeStreamResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def raise_for_status(self) -> None:
            pass

        def iter_lines(self):
            for delta in deltas:
                yield "data: " + json.dumps({"choices": [{"delta": delta}]})
            yield 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}'
            yield "data: [DONE]"

    def fake_stream(*_args, **kwargs):
        request_bodies.append(kwargs["json"])
        return FakeStreamResponse()

    monkeypatch.setattr(
        "score_trans.services.ai.providers._http.httpx.stream", fake_stream
    )
    dao = AiChatDao(tmp_path / "ai_chat.db")
    service = AiChatService(
        dao=dao,
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=SenseNovaChatProvider(
            base_url="https://token.sensenova.cn/v1",
            model="sensenova-6.9-flash",
            api_key="test-key",
        ),
    )
    session = service.create_session()
    previous = "<think>这条旧回复开启了思考。</think>\n\n旧回复正文"
    dao.add_exchange(
        session.id,
        user_content="上一条",
        assistant_content=previous,
        title_if_empty="上一条",
    )
    events = list(
        service.stream_message("现在检查", session_id=session.id, enable_thinking=False)
    )

    assert request_bodies[0]["reasoning_effort"] == "none"
    assert [data for event, data in events if event == "delta"] == [
        "7 < 8；",
        "已检查。",
    ]
    assert [
        item.content
        for item in service.get_messages(session.id)
        if item.role == "assistant"
    ] == [previous, "7 < 8；已检查。"]
