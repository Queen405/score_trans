from __future__ import annotations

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
    merge_page_jianpu_texts,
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
    assert "// @page 2\n1=C\n4/4\ntempo=60" in merged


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
        service.dao.add_exchange(
            session.id,
            user_content=f"旧问题 {index}",
            assistant_content=f"旧回答 {index}",
        )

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
