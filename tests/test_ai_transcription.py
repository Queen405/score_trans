from __future__ import annotations

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from score_trans.api.app import create_app
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.ai.actions import AiActions
from score_trans.models.ai.schemas import AiTranscribeRequest
from score_trans.models.common.errors import AITranscriptionError
from score_trans.models.common.messages import technical
from score_trans.models.settings.config import ToolConfig
from score_trans.services.ai.chat_service import MAX_CONTEXT_MESSAGES, AiChatService
from score_trans.services.ai.core import VisionPageResult, parse_vision_page_result
from score_trans.services.ai.core import prompts as prompt_config
from score_trans.services.ai.providers._http import (
    chat_completion_chunks,
    chat_completions,
)
from score_trans.services.ai.providers._vision import (
    OpenAICompatibleVisionTranscriber,
)
from score_trans.services.ai.providers.dashscope import DashScopeVisionProvider
from score_trans.services.ai.providers.mock import MockVisionJianpuProvider
from score_trans.services.ai.providers.openai_compatible import (
    OpenAICompatibleVisionProvider,
)
from score_trans.services.ai.providers.sensenova import SenseNovaVisionProvider
from score_trans.services.ai.transcription import (
    AiTranscriptionService,
    ensure_jianpu_header,
    extract_header,
    merge_page_jianpu_texts,
    previous_page_context,
)
from score_trans.services.ai.transcription.validation import validate_jianpu_text
from score_trans.services.files.upload_service import UploadService
from score_trans.utils.pdf import pdf_to_png_pages


class FakeSettings:
    def __init__(self, config: ToolConfig) -> None:
        self.config = config

    def load(self) -> ToolConfig:
        return self.config


class CapturingTranscriber:
    def __init__(self) -> None:
        self.render_dpi: int | None = None

    def transcribe(self, *args, render_dpi: int, **kwargs):
        self.render_dpi = render_dpi
        raise RuntimeError("capture complete")


def test_ai_page_merge_preserves_measure_level_tempo_changes() -> None:
    first = "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |"
    second = "1=C\n4/4\ntempo=60\n1 2 3 4 |\ntempo=100\n5 6 7 1 |"

    merged = merge_page_jianpu_texts([first, second])

    assert "tempo=120" in merged
    assert "tempo=80\n5 6 7 1 |" in merged
    assert "tempo=100\n5 6 7 1 |" in merged
    assert "tempo=60" not in merged
    assert extract_header(first)["tempo"] == "120"


def test_ai_header_keeps_initial_tempo_when_body_has_a_later_change() -> None:
    text = "1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |"

    normalized = ensure_jianpu_header(text, target_key="C", tempo=120)

    assert normalized.count("tempo=") == 2
    assert "tempo=120" in normalized.splitlines()[:3]
    assert "tempo=80\n5 6 7 1 |" in normalized


@pytest.mark.parametrize(
    "provider_class",
    [
        OpenAICompatibleVisionProvider,
        DashScopeVisionProvider,
        SenseNovaVisionProvider,
    ],
)
def test_vision_providers_share_one_transcription_implementation(
    provider_class,
) -> None:
    assert issubclass(provider_class, OpenAICompatibleVisionTranscriber)
    assert (
        provider_class.transcribe_page
        is OpenAICompatibleVisionTranscriber.transcribe_page
    )


def test_empty_ai_prompt_yaml_reports_missing_required_field(
    tmp_path: Path,
    monkeypatch,
) -> None:
    (tmp_path / "ai_prompt.yaml").write_text("", encoding="utf-8")
    previous = prompt_config._PROMPT_CONFIG
    monkeypatch.setattr(prompt_config, "CONFIG_DIR", tmp_path)
    prompt_config._PROMPT_CONFIG = None
    try:
        with pytest.raises(AITranscriptionError, match="prompt_template"):
            prompt_config.build_jianpu_prompt(
                target_key="C",
                title=None,
                page_index=0,
                extra_prompt=None,
            )
    finally:
        prompt_config._PROMPT_CONFIG = previous


def test_ai_transcribe_route_is_registered() -> None:
    paths = set(create_app().openapi()["paths"])
    schema = create_app().openapi()["components"]["schemas"]["AiTranscribeRequest"]

    assert "/ai/transcribe" in paths
    assert "file_id" in schema["properties"]
    assert "render_dpi" in schema["properties"]
    assert schema["properties"]["instrument_profile"]["default"] == "general"


@pytest.mark.parametrize(
    ("requested_dpi", "expected_dpi"),
    [(None, 271), (320, 320)],
)
def test_ai_actions_injects_render_dpi_at_execution_boundary(
    tmp_path: Path,
    requested_dpi: int | None,
    expected_dpi: int,
) -> None:
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "score.png"
    source.write_bytes(b"fake png")
    transcriber = CapturingTranscriber()
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=transcriber,  # type: ignore[arg-type]
        default_render_dpi=271,
    )

    with pytest.raises(RuntimeError, match="capture complete"):
        actions.transcribe_score(
            AiTranscribeRequest(
                file_id=uploads.register(source),
                render_dpi=requested_dpi,
            )
        )

    assert transcriber.render_dpi == expected_dpi


def test_erhu_ai_transcription_injects_profile_prompt_and_metadata(
    tmp_path: Path,
) -> None:
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "score.png"
    source.write_bytes(b"fake png")
    file_id = uploads.register(source)
    provider = MockVisionJianpuProvider()
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=AiTranscriptionService(provider),
    )

    response = actions.transcribe_score(
        AiTranscribeRequest(
            file_id=file_id,
            target_key="C",
            instrument_profile="erhu",
        )
    )

    assert provider.prompts
    assert "二胡识别模式" in (provider.prompts[0] or "")
    assert "^lg=拉弓（出弓）" in (provider.prompts[0] or "")
    assert "instrument=erhu" in response.merged_jianpu_text


def test_guzheng_ai_transcription_injects_catalog_and_metadata(
    tmp_path: Path,
) -> None:
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "guzheng.png"
    source.write_bytes(b"fake png")
    file_id = uploads.register(source)
    provider = MockVisionJianpuProvider()
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=AiTranscriptionService(provider),
    )

    response = actions.transcribe_score(
        AiTranscribeRequest(
            file_id=file_id,
            target_key="C",
            instrument_profile="guzheng",
        )
    )

    prompt = provider.prompts[0] or ""
    assert "古筝识别模式" in prompt
    assert "^l=摇指" in prompt
    assert "^sy=扫摇" in prompt
    assert "^st=双托" in prompt
    assert "双托、双抹和琶音后必须是和弦" in prompt
    assert "instrument=guzheng" in response.merged_jianpu_text


def test_ai_chat_routes_are_registered() -> None:
    paths = set(create_app().openapi()["paths"])
    schema = create_app().openapi()["components"]["schemas"]["AiChatRequest"]

    assert "/ai/chat/stream" in paths
    assert "/ai/chat/sessions" in paths
    assert "/ai/chat/sessions/{session_id}/messages" in paths
    assert "jianpu_text" in schema["properties"]
    assert "enable_thinking" in schema["properties"]


def test_ai_action_transcribes_uploaded_image_with_mock_provider(
    tmp_path: Path,
) -> None:
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "score.png"
    source.write_bytes(b"fake png")
    file_id = uploads.register(source)
    provider = MockVisionJianpuProvider(
        [
            VisionPageResult(
                title="小星星",
                key="C",
                meter="4/4",
                jianpu_text="1=C\n4/4\n1 1 5 5 |",
                warnings=["第二小节看不清"],
                confidence=0.86,
            )
        ]
    )
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=AiTranscriptionService(provider),
    )

    response = actions.transcribe_score(
        AiTranscribeRequest(file_id=file_id, target_key="C")
    )

    assert response.pages[0].page_image_file_id == file_id
    assert "1 1 5 5" in response.pages[0].jianpu_text
    assert "1 1 5 5" in uploads.get_path(response.jianpu_file_id).read_text(
        encoding="utf-8"
    )
    assert response.pages[0].warnings == [
        technical("warning.provider", "第二小节看不清")
    ]


def test_ai_action_flags_dotted_duration_prefix_variant(tmp_path: Path) -> None:
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "score.png"
    source.write_bytes(b"fake png")
    file_id = uploads.register(source)
    provider = MockVisionJianpuProvider(
        [
            VisionPageResult(
                key="C",
                meter="4/4",
                jianpu_text="1=C\n4/4\nh.4' 1 |",
            )
        ]
    )
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=AiTranscriptionService(provider),
    )

    response = actions.transcribe_score(
        AiTranscribeRequest(file_id=file_id, target_key="C")
    )

    page = response.pages[0]
    # The legacy `h.4'` (dot before degree) is no longer normalized — it is
    # rejected by the parser and surfaced as a validation error instead.
    assert page.jianpu_text == "1=C\n4/4\nh.4' 1 |"
    assert any(err.key == "diagnostic.dot" for err in page.validation_errors)


def test_ai_action_measure_duration_warnings_follow_saved_config(
    tmp_path: Path,
) -> None:
    config = ToolConfig(
        work_dir=tmp_path / "work",
        jianpu_measure_duration_check=True,
    )
    uploads = UploadService(config)
    source = tmp_path / "score.png"
    source.write_bytes(b"fake png")
    provider = MockVisionJianpuProvider(
        [
            VisionPageResult(
                key="C",
                meter="4/4",
                jianpu_text="1=C\n4/4\n1 2 3 |",
            )
        ]
    )
    actions = AiActions(
        uploads=uploads,
        settings=FakeSettings(config),  # type: ignore[arg-type]
        transcriber=AiTranscriptionService(provider),
    )

    response = actions.transcribe_score(
        AiTranscribeRequest(file_id=uploads.register(source), target_key="C")
    )

    assert response.pages[0].validation_errors[0].key == "diagnostic.underfull"


def test_pdf_to_png_pages_creates_one_png_per_page(tmp_path: Path) -> None:
    import fitz

    pdf_path = tmp_path / "score.pdf"
    doc = fitz.open()
    for page_no in range(2):
        page = doc.new_page(width=200, height=120)
        page.insert_text((24, 48), f"Page {page_no + 1}")
    doc.save(pdf_path)
    doc.close()

    paths = pdf_to_png_pages(pdf_path, tmp_path / "pages", dpi=72)

    assert len(paths) == 2
    assert all(path.exists() for path in paths)


def test_pdf_to_png_pages_distinguishes_zero_from_no_limit(tmp_path: Path) -> None:
    import fitz

    pdf_path = tmp_path / "score.pdf"
    doc = fitz.open()
    doc.new_page(width=200, height=120)
    doc.new_page(width=200, height=120)
    doc.save(pdf_path)
    doc.close()

    assert pdf_to_png_pages(pdf_path, tmp_path / "none", dpi=72, max_pages=0) == []
    assert len(pdf_to_png_pages(pdf_path, tmp_path / "one", dpi=72, max_pages=1)) == 1
    assert (
        len(pdf_to_png_pages(pdf_path, tmp_path / "all", dpi=72, max_pages=None)) == 2
    )


def test_pdf_to_png_pages_rejects_negative_limit(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_pages"):
        pdf_to_png_pages(
            tmp_path / "not-opened.pdf",
            tmp_path / "pages",
            dpi=72,
            max_pages=-1,
        )

    assert not (tmp_path / "pages").exists()


def test_ai_plain_text_response_falls_back_to_jianpu_text() -> None:
    result = parse_vision_page_result("title=中阮\n1=C\n4/4\n1 2 3 4 |")

    assert result.jianpu_text.startswith("title=中阮")
    assert result.local_warnings[0].key == "warning.plainText"


def test_ai_validation_applies_accidental_mode() -> None:
    text = "1=C\n4/4\nb7 #4 1 2 |"

    sharp, sharp_errors = validate_jianpu_text(text, accidental_mode="sharp")
    flat, flat_errors = validate_jianpu_text(text, accidental_mode="flat")

    assert sharp_errors == []
    assert flat_errors == []
    assert "#6 #4 1 2 |" in sharp
    assert "b7 b5 1 2 |" in flat


def test_ai_validation_measure_duration_warnings_follow_setting() -> None:
    text = "1=C\n4/4\n1 2 3 |"

    _unchanged, disabled_errors = validate_jianpu_text(
        text,
        check_measure_durations=False,
    )
    _unchanged, enabled_errors = validate_jianpu_text(
        text,
        check_measure_durations=True,
    )

    assert disabled_errors == []
    assert enabled_errors[0].key == "diagnostic.underfull"
    assert enabled_errors[0].params == {
        "measureNumber": 1,
        "actual": "3",
        "target": "4",
    }


def test_ai_chat_injects_jianpu_syntax_and_limits_memory(
    tmp_path: Path,
) -> None:
    captured_messages: list[list[dict]] = []

    class CapturingChatProvider:
        def stream_chat(self, messages, *, enable_thinking=None):
            captured_messages.append(messages)
            yield "已检查"

    settings = SettingsDao(tmp_path / "settings.db")
    settings.set("assistant_api_key", "test-key")
    settings.set("assistant_base_url", "https://apihub.agnes-ai.com/v1")
    settings.set("assistant_model", "agnes-3.0-flash")
    service = AiChatService(
        dao=AiChatDao(tmp_path / "ai_chat.db"),
        settings=settings,
        provider=CapturingChatProvider(),  # type: ignore[arg-type]
    )
    session = service.create_session()
    for index in range(21):
        service.dao.add_message(session.id, "user", f"旧问题 {index}")
        service.dao.add_message(session.id, "assistant", f"旧回答 {index}")

    list(
        service.stream_message(
            "帮我检查和弦",
            session_id=session.id,
            jianpu_text="1=C\n4/4\n[1,3,5] |",
        )
    )

    messages = captured_messages[-1]
    assert messages[0]["role"] == "system"
    assert "项目简谱语法" in messages[0]["content"]
    assert "[1+3+5]" in messages[0]["content"]
    assert len(messages[1:]) == MAX_CONTEXT_MESSAGES
    assert "【当前工作台简谱文本】" in messages[-1]["content"]
    assert "[1,3,5]" in messages[-1]["content"]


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
        model="sensenova-6.8-flash",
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
        model="sensenova-6.8-flash",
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


def test_sensenova_vision_provider_registered() -> None:
    from score_trans.services.ai.core.registry import available_providers

    assert "sensenova" in available_providers()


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
            model="sensenova-6.8-flash",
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


def test_ai_chat_dao_accepts_system_messages(tmp_path: Path) -> None:
    dao = AiChatDao(tmp_path / "ai_chat.db")
    session = dao.create_session("session-system")

    message = dao.add_message(session.id, "system", "项目级系统提示")

    assert message.role == "system"
    assert dao.list_messages(session.id) == [message]


def test_ai_chat_dao_migrates_legacy_role_constraint_without_data_loss(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy-ai-chat.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE ai_chat_session (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '新对话',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            CREATE TABLE ai_chat_message (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES ai_chat_session(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            INSERT INTO ai_chat_session (id, title) VALUES ('legacy', '旧会话');
            INSERT INTO ai_chat_message (session_id, role, content)
            VALUES ('legacy', 'user', '保留的旧消息');
            """
        )

    dao = AiChatDao(db_path)
    system = dao.add_message("legacy", "system", "迁移后的系统消息")

    messages = dao.list_messages("legacy")
    assert [(item.role, item.content) for item in messages] == [
        ("user", "保留的旧消息"),
        ("system", "迁移后的系统消息"),
    ]
    assert system.id > messages[0].id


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
                dao.add_message,
                session.id,
                "user",
                "等待短暂写锁",
            )
            time.sleep(0.05)
            assert not future.done()
            lock_conn.commit()
            message = future.result(timeout=2)
    finally:
        lock_conn.close()

    assert message.content == "等待短暂写锁"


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
