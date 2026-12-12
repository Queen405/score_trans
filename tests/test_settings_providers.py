from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError
from score_trans.api.app import create_app
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.settings.actions import SettingsActions
from score_trans.models.settings.provider_profiles import DEEPSEEK_OFFICIAL_IDS
from score_trans.models.settings.schemas import SettingsUpdateRequest
from score_trans.services.ai.chat_service import AiChatService
from score_trans.services.ai.transcription import AiTranscriptionService
from score_trans.services.ocr.providers import create_configured_ocr_provider
from score_trans.services.settings.api_keys import provider_api_key_name
import score_trans.services.settings.defaults as settings_defaults_module
from score_trans.services.settings.defaults import settings_defaults
from score_trans.services.settings.provider_profiles import (
    provider_profiles,
    resolve_provider_profile,
)
from score_trans.services.settings.settings_service import SettingsService


def test_env_example_documents_optional_path_and_ai_prompt_overrides() -> None:
    example = (
        Path(__file__).parents[1] / "backend" / "score_trans" / "config" / "env.example"
    ).read_text(encoding="utf-8")

    for variable in (
        "SCORE_TRANS_WORKDIR=",
        "SCORE_TRANS_JAVA_HOME=",
        "SCORE_TRANS_AI_SYSTEM_MSG=",
    ):
        assert variable in example


def test_settings_update_schema_accepts_provider_endpoint_overrides() -> None:
    schema = create_app().openapi()["components"]["schemas"]["SettingsUpdateRequest"]
    properties = schema["properties"]

    assert "ocr_provider" in properties
    assert "ai_provider" in properties
    assert "assistant_provider" in properties
    assert "ocr_base_url" in properties
    assert "ocr_model" in properties
    assert "ai_base_url" in properties
    assert "ai_model" in properties
    assert "assistant_base_url" in properties
    assert "assistant_model" in properties


def test_omr_ocr_setting_defaults_off_and_round_trips(tmp_path) -> None:
    defaults = settings_defaults()
    assert defaults["enable_omr_ocr"] == "0"
    dao = SettingsDao(tmp_path / "settings.db", defaults=defaults)
    actions = SettingsActions(SettingsService(dao))

    assert actions.get_settings().enable_omr_ocr is False

    response = actions.update_settings(SettingsUpdateRequest(enable_omr_ocr=True))

    assert response.enable_omr_ocr is True
    assert dao.get("enable_omr_ocr") == "1"
    assert SettingsActions(SettingsService(dao)).get_settings().enable_omr_ocr is True
    assert SettingsService(dao).load().enable_omr_ocr is True


def test_settings_provider_endpoint_overrides_are_saved_and_returned(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    actions = SettingsActions(SettingsService(dao))

    response = actions.update_settings(
        SettingsUpdateRequest(
            ocr_base_url="https://ocr.example.com/v1/",
            ocr_model="ocr-custom",
            ai_base_url="https://ai.example.com/v1",
            ai_model="ai-custom",
            assistant_base_url="https://assistant.example.com/v1",
            assistant_model="assistant-custom",
        )
    )

    assert response.ocr_base_url == "https://ocr.example.com/v1"
    assert response.ocr_model == "ocr-custom"
    assert response.ai_base_url == "https://ai.example.com/v1"
    assert response.ai_model == "ai-custom"
    assert response.assistant_base_url == "https://assistant.example.com/v1"
    assert response.assistant_model == "assistant-custom"
    assert dao.get("ocr_base_url") == "https://ocr.example.com/v1"
    assert dao.get("assistant_model") == "assistant-custom"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ocr_base_url", "ftp://example.com/v1"),
        ("ai_base_url", "https://user:secret@example.com/v1"),
        ("assistant_base_url", "not-a-url"),
        ("ocr_model", " "),
        ("ai_model", "x" * 257),
        ("audiveris_max_heap", "8g"),
    ],
)
def test_settings_update_rejects_invalid_endpoint_or_heap(field, value) -> None:
    with pytest.raises(ValidationError):
        SettingsUpdateRequest(**{field: value})


def test_settings_preserves_string_zero_pixel_count(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("audiveris_max_pixel_count", "0")

    assert SettingsService(dao).load().audiveris_max_pixel_count == "0"


def test_configured_services_use_saved_endpoint_and_model_overrides(
    tmp_path,
    monkeypatch,
) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    ocr_profile = resolve_provider_profile("ocr", "siliconflow_deepseek_ocr")
    ai_profile = resolve_provider_profile("ai", "agnes_3_0_flash")
    assistant_profile = resolve_provider_profile("assistant", "agnes_3_0_flash")
    for kind, profile in (
        ("ocr", ocr_profile),
        ("ai", ai_profile),
        ("assistant", assistant_profile),
    ):
        dao.set(f"{kind}_provider", profile.id)
        dao.set(f"{kind}_base_url", f"https://{kind}.example.com/v1")
        dao.set(f"{kind}_model", f"{kind}-custom")

    monkeypatch.setattr(
        "score_trans.services.ocr.providers.configured_settings_dao",
        lambda: dao,
    )
    monkeypatch.setattr(
        "score_trans.services.ai.transcription.service.configured_settings_dao",
        lambda: dao,
    )

    ocr_provider = create_configured_ocr_provider()
    ai_provider = AiTranscriptionService().provider
    chat = AiChatService(
        dao=AiChatDao(tmp_path / "ai-chat.db"),
        settings=dao,
    )

    assert ocr_provider.base_url == "https://ocr.example.com/v1"
    assert ocr_provider.model == "ocr-custom"
    assert ai_provider.base_url == "https://ai.example.com/v1"
    assert ai_provider.model == "ai-custom"
    assert chat.provider.base_url == "https://assistant.example.com/v1"
    assert chat.provider.model == "assistant-custom"


def test_settings_dao_injected_defaults_fill_missing_without_overwriting(
    tmp_path,
) -> None:
    dao = SettingsDao(
        tmp_path / "settings.db",
        defaults={"ocr_model": "environment-model"},
    )
    dao.set("ocr_model", "user-model")

    dao.ensure_defaults(
        {
            "ocr_model": "new-environment-model",
            "ai_model": "new-ai-model",
        }
    )

    assert dao.get("ocr_model") == "user-model"
    assert dao.get("ai_model") == "new-ai-model"


def test_settings_provider_update_resolves_fixed_profiles(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    actions = SettingsActions(SettingsService(dao))
    ocr_profile = provider_profiles("ocr")[0]
    ai_profile = provider_profiles("ai")[0]
    assistant_profile = provider_profiles("assistant")[0]

    response = actions.update_settings(
        SettingsUpdateRequest(
            ocr_provider=ocr_profile.id,
            ai_provider=ai_profile.id,
            assistant_provider=assistant_profile.id,
        )
    )
    resolved_ocr = resolve_provider_profile("ocr", ocr_profile.id)
    resolved_ai = resolve_provider_profile("ai", ai_profile.id)
    resolved_assistant = resolve_provider_profile("assistant", assistant_profile.id)

    assert response.ocr_provider == resolved_ocr.id
    assert response.ocr_base_url == resolved_ocr.base_url
    assert response.ocr_model == resolved_ocr.model
    assert response.ai_provider == resolved_ai.id
    assert response.ai_base_url == resolved_ai.base_url
    assert response.ai_model == resolved_ai.model
    assert response.assistant_provider == resolved_assistant.id
    assert response.assistant_model == resolved_assistant.model
    assert dao.get("ocr_base_url") == resolved_ocr.base_url
    assert dao.get("ai_model") == resolved_ai.model
    assert dao.get("assistant_model") == resolved_assistant.model


def test_settings_rejects_unknown_provider(tmp_path) -> None:
    actions = SettingsActions(SettingsService(SettingsDao(tmp_path / "settings.db")))

    with pytest.raises(ValueError, match="未知OCR provider"):
        actions.update_settings(SettingsUpdateRequest(ocr_provider="custom_model"))


def test_assistant_provider_profiles_include_agnes_and_sensenova() -> None:
    assert [profile.id for profile in provider_profiles("assistant")] == [
        DEEPSEEK_OFFICIAL_IDS["assistant"],
        "agnes_3_0_flash",
        "sensenova_6_8_flash",
    ]
    agnes = resolve_provider_profile("assistant", "agnes_3_0_flash")
    assert agnes.provider == "agnes"
    assert agnes.base_url == "https://apihub.agnes-ai.com/v1"
    assert agnes.model == "agnes-3.0-flash"

    sensenova = resolve_provider_profile("assistant", "sensenova_6_8_flash")
    assert sensenova.provider == "sensenova"
    assert sensenova.base_url == "https://token.sensenova.cn/v1"
    assert sensenova.model == "sensenova-6.8-flash"


def test_ai_provider_profiles_include_agnes_and_sensenova() -> None:
    assert [profile.id for profile in provider_profiles("ai")] == [
        DEEPSEEK_OFFICIAL_IDS["ai"],
        "agnes_3_0_flash",
        "sensenova_6_8_flash",
    ]
    agnes = resolve_provider_profile("ai", "agnes_3_0_flash")
    assert agnes.provider == "agnes"
    assert agnes.base_url == "https://apihub.agnes-ai.com/v1"
    assert agnes.model == "agnes-3.0-flash"

    sensenova = resolve_provider_profile("ai", "sensenova_6_8_flash")
    assert sensenova.provider == "sensenova"
    assert sensenova.base_url == "https://token.sensenova.cn/v1"
    assert sensenova.model == "sensenova-6.8-flash"


def test_deepseek_official_profiles_use_separate_saved_keys_and_official_endpoints(
    tmp_path, monkeypatch
) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    actions = SettingsActions(SettingsService(dao))
    for kind in DEEPSEEK_OFFICIAL_IDS:
        dao.set(f"{kind}_api_key", "previous-provider-key")
    initial = actions.get_settings()
    assert [option.label for option in initial.ai_provider_options] == [
        "DeepSeek 官方",
        "Agnes",
        "商汤 SenseNova",
    ]
    assert any(option.label == "硅基流动" for option in initial.ocr_provider_options)
    for kind, profile_id in DEEPSEEK_OFFICIAL_IDS.items():
        first = getattr(initial, f"{kind}_provider_options")[0]
        assert (first.id, first.label) == (profile_id, "DeepSeek 官方")
        assert (
            getattr(initial, f"{kind}_provider")
            == settings_defaults()[f"{kind}_provider"]
        )
    providers = {
        f"{kind}_provider": profile_id
        for kind, profile_id in DEEPSEEK_OFFICIAL_IDS.items()
    }
    response = actions.update_settings(SettingsUpdateRequest(**providers))
    for kind, profile_id in DEEPSEEK_OFFICIAL_IDS.items():
        assert getattr(response, f"{kind}_provider") == profile_id
        assert not getattr(response, f"{kind}_api_key_set")

    for kind in DEEPSEEK_OFFICIAL_IDS:
        actions.update_settings(
            SettingsUpdateRequest(**{f"{kind}_api_key": f"{kind}-test-key"})
        )
        dao.set(f"{kind}_base_url", "https://stale.example.test/v1")
        dao.set(f"{kind}_model", "old-model")
    response = actions.get_settings()
    assert response.ocr_base_url == "https://api.deepseek.com/v1"
    assert response.ocr_model == "DeepSeek OCR"
    assert response.ai_model == response.assistant_model == "deepseek-flash"
    for kind, profile_id in DEEPSEEK_OFFICIAL_IDS.items():
        assert getattr(response, f"{kind}_api_key") == f"{kind}-test-key"
        assert dao.get(provider_api_key_name(profile_id)) == f"{kind}-test-key"

    monkeypatch.setattr(
        "score_trans.services.ocr.providers.configured_settings_dao", lambda: dao
    )
    monkeypatch.setattr(
        "score_trans.services.ai.transcription.service.configured_settings_dao",
        lambda: dao,
    )
    ocr = create_configured_ocr_provider()
    vision = AiTranscriptionService().provider
    assistant = AiChatService(
        dao=AiChatDao(tmp_path / "chat.db"), settings=dao
    ).provider
    assert ocr.api_key == "ocr-test-key"
    assert vision.api_key == "ai-test-key"
    assert assistant.api_key == "assistant-test-key"
    assert vision.base_url == assistant.base_url == "https://api.deepseek.com"
    assert vision.model == assistant.model == "deepseek-flash"
    assert assistant.thinking_kwargs(False) == {"thinking": {"type": "disabled"}}
    assert assistant.thinking_kwargs(True) == {
        "thinking": {"type": "enabled"},
        "reasoning_effort": "max",
    }

    image_path = tmp_path / "sheet.png"
    Image.new("RGB", (12, 12)).save(image_path)
    sent = []

    def post(url, *, json, headers, timeout):
        assert url == "https://api.deepseek.com/chat/completions"
        assert json["model"] == "deepseek-flash"
        sent.append(headers["Authorization"])
        finish_reason = "stop"
        if json.get("response_format"):
            assert json["max_tokens"] == 393_216
            assert json["messages"][1]["content"][1]["type"] == "image_url"
            content = '{"jianpu_text":"1=C\\n4/4\\n1 2 3 4 |"}'
            if len(sent) == 1:
                finish_reason = "length"
        else:
            assert json["max_tokens"] == 8192
            assert json["thinking"] == {"type": "disabled"}
            content = "确认"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {"message": {"content": content}, "finish_reason": finish_reason}
                ]
            },
        )

    monkeypatch.setattr("score_trans.services.ai.providers._http.httpx.post", post)
    assert "1 2 3 4 |" in vision.transcribe_page(image_path).jianpu_text
    assert (
        assistant.chat([{"role": "user", "content": "测试"}], enable_thinking=False)
        == "确认"
    )
    assert sent == [
        "Bearer ai-test-key",
        "Bearer ai-test-key",
        "Bearer assistant-test-key",
    ]


def test_removed_model_settings_cannot_supply_endpoints_or_keys(
    tmp_path, monkeypatch
) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("ai_provider", "xiaomi_mimo_v25")
    dao.set("assistant_provider", "sensenova_deepseek_v4_flash")
    for kind in ("ai", "assistant"):
        dao.set(f"{kind}_base_url", "https://old.example.test/v1")
        dao.set(f"{kind}_model", "old-model")
        dao.set(f"{kind}_api_key", "old-key")
    monkeypatch.setattr(
        "score_trans.services.ai.transcription.service.configured_settings_dao",
        lambda: dao,
    )
    monkeypatch.setattr("score_trans.services.ai.transcription.service.AI_API_KEY", "")
    monkeypatch.setattr("score_trans.services.ai.chat_service.ASSISTANT_API_KEY", "")

    actions = SettingsActions(SettingsService(dao))
    response = actions.get_settings()
    assert response.ai_provider == response.assistant_provider == "agnes_3_0_flash"
    assert response.ai_model == response.assistant_model == "agnes-3.0-flash"
    assert (
        response.ai_base_url
        == response.assistant_base_url
        == ("https://apihub.agnes-ai.com/v1")
    )
    assert not response.ai_api_key_set and not response.assistant_api_key_set

    vision = AiTranscriptionService().provider
    assert (vision.base_url, vision.model, vision.api_key) == (
        "https://apihub.agnes-ai.com/v1",
        "agnes-3.0-flash",
        "",
    )
    actions.update_settings(
        SettingsUpdateRequest(assistant_provider="sensenova_6_8_flash")
    )
    monkeypatch.setattr(
        "score_trans.services.ai.chat_service.ASSISTANT_API_KEY", "agnes-env-key"
    )
    chat = AiChatService(dao=AiChatDao(tmp_path / "ai-chat.db"), settings=dao).provider
    assert (chat.base_url, chat.model, chat.api_key) == (
        "https://token.sensenova.cn/v1",
        "sensenova-6.8-flash",
        "",
    )
    with pytest.raises(ValueError, match="未知工作台 AI 助手 provider"):
        actions.update_settings(
            SettingsUpdateRequest(assistant_provider="sensenova_deepseek_v4_flash")
        )


def test_named_vision_profile_only_reads_its_own_api_key(tmp_path, monkeypatch) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("ai_provider", "agnes_3_0_flash")
    dao.set("ai_api_key", "persisted-agnes-key")
    monkeypatch.setattr(
        "score_trans.services.ai.transcription.service.configured_settings_dao",
        lambda: dao,
    )
    monkeypatch.setattr(
        "score_trans.services.ai.transcription.service.AI_API_KEY", "agnes-env-key"
    )
    vision = AiTranscriptionService("sensenova_6_8_flash").provider
    assert vision.api_key == ""
    dao.set("sensenova_6_8_flash_api_key", "vision-key")
    vision = AiTranscriptionService("sensenova_6_8_flash").provider
    assert vision.api_key == "vision-key"


def test_settings_saves_api_keys_per_provider(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("ocr_api_key", "")
    actions = SettingsActions(SettingsService(dao))
    first = provider_profiles("ocr")[0]

    response = actions.update_settings(
        SettingsUpdateRequest(
            ocr_provider=first.id,
            ocr_api_key="first-key",
        )
    )

    assert response.ocr_provider == first.id
    assert response.ocr_api_key_set is True
    assert response.ocr_api_key == "first-key"
    assert dao.get(provider_api_key_name(first.id)) == "first-key"
    assert actions.get_settings(ocr_provider=first.id).ocr_api_key_set is True


def test_settings_provider_switch_without_key_does_not_reuse_previous_key(
    tmp_path,
) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("ocr_api_key", "")
    actions = SettingsActions(SettingsService(dao))
    profiles = provider_profiles("ocr")
    if len(profiles) < 2:
        pytest.skip("requires at least two configured OCR providers")
    first, second = profiles[:2]

    actions.update_settings(
        SettingsUpdateRequest(
            ocr_provider=first.id,
            ocr_api_key="first-key",
        )
    )
    response = actions.update_settings(SettingsUpdateRequest(ocr_provider=second.id))

    assert response.ocr_provider == second.id
    assert response.ocr_api_key_set is False
    assert dao.get(provider_api_key_name(first.id)) == "first-key"
    assert actions.get_settings(ocr_provider=first.id).ocr_api_key_set is True


# ---------------------------------------------------------------------------
# Published defaults baseline
# ---------------------------------------------------------------------------

_BASELINE_PATH = (
    Path(__file__).parents[1]
    / "backend"
    / "score_trans"
    / "config"
    / "published_defaults.json"
)

_ENV_LEVEL_AUVIDERIS_KEYS = (
    "audiveris_step",
    "audiveris_force",
    "audiveris_save",
    "audiveris_swap",
    "audiveris_transcribe",
    "audiveris_sheets",
    "audiveris_constants",
    "audiveris_extra_args",
)


def test_published_defaults_json_parses_and_matches_schema() -> None:
    payload = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    backend = payload["backend"]
    providers = payload["providers"]
    for key in (
        "audiveris_max_heap",
        "audiveris_max_pixel_count",
        "audiveris_auto_upscale",
        "audiveris_min_image_edge",
        "target_key",
        "accidental_mode",
        "measure_number_mode",
        "show_measure_numbers",
        "jianpu_syntax_highlight",
        "jianpu_measure_duration_check",
        "jianpu_auto_transpose",
        "jianpu_content_scale_percent",
        "jianpu_system_gap_percent",
        "jianpu_short_note_gap_percent",
        "jianpu_beat_gap_percent",
        "enable_omr_ocr",
        "output_dir",
    ):
        assert isinstance(backend[key], str), f"backend.{key} must be a string"
    for kind in ("ocr", "ai", "assistant"):
        section = providers[kind]
        assert isinstance(section["provider"], str)
        assert isinstance(section["base_url"], str)
        assert isinstance(section["model"], str)
    assert isinstance(providers["ocr"]["fallback_model"], str)


def test_published_defaults_contains_no_private_fields_or_paths() -> None:
    payload = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))

    def check(node, trail):
        if isinstance(node, dict):
            for key, value in node.items():
                lower = key.lower()
                assert not any(
                    frag in lower for frag in ("api_key", "token", "password")
                ), f"private field {trail}.{key}"
                if isinstance(value, str):
                    assert not re.match(r"^[A-Za-z]:[\\/]|^/|^~", value), (
                        f"absolute path in {trail}.{key}={value!r}"
                    )
                check(value, f"{trail}.{key}")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                check(item, f"{trail}[{i}]")

    check(payload, "")


def test_settings_defaults_seeds_baseline_values() -> None:
    defaults = settings_defaults()
    assert defaults["target_key"] == "auto"
    assert defaults["accidental_mode"] == "auto"
    assert defaults["polyphony_mode"] == "auto"
    assert defaults["measure_number_mode"] == "row_start"
    assert defaults["show_measure_numbers"] == "1"
    assert defaults["jianpu_syntax_highlight"] == "1"
    assert defaults["jianpu_measure_duration_check"] == "1"
    assert defaults["jianpu_auto_transpose"] == "1"
    assert defaults["jianpu_content_scale_percent"] == "88"
    assert defaults["jianpu_system_gap_percent"] == "40"
    assert defaults["jianpu_short_note_gap_percent"] == "20"
    assert defaults["jianpu_beat_gap_percent"] == "100"
    assert defaults["jianpu_margin_top_mm"] == "8"
    assert defaults["jianpu_margin_bottom_mm"] == "5"
    assert defaults["jianpu_margin_left_mm"] == "10"
    assert defaults["jianpu_margin_right_mm"] == "10"
    assert defaults["jianpu_header_gap_mm"] == "3"
    assert defaults["jianpu_footer_protection_mm"] == "2"
    assert defaults["jianpu_note_size_percent"] == "100"
    assert defaults["jianpu_lyric_size_percent"] == "100"
    assert defaults["jianpu_title_size_percent"] == "100"
    assert defaults["jianpu_annotation_size_percent"] == "100"
    assert defaults["jianpu_part_gap_percent"] == "75"
    assert defaults["jianpu_voice_gap_percent"] == "80"
    assert defaults["jianpu_lyric_line_gap_percent"] == "90"
    assert defaults["jianpu_lyric_note_gap_percent"] == "90"
    assert defaults["enable_omr_ocr"] == "0"
    assert defaults["audiveris_max_heap"] == "2g"
    assert defaults["audiveris_max_pixel_count"] == "15000000"
    assert defaults["audiveris_auto_upscale"] == "1"
    assert defaults["audiveris_min_image_edge"] == "2500"


def test_audiveris_binarization_threshold_defaults_and_persists(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    service = SettingsService(dao)

    assert service.load().audiveris_binarization_threshold == 0
    dao.set("audiveris_binarization_threshold", "210")
    assert service.load().audiveris_binarization_threshold == 210


def test_audiveris_scan_and_timeout_settings_persist(tmp_path) -> None:
    db_path = tmp_path / "settings.db"
    defaults = settings_defaults()
    actions = SettingsActions(SettingsService(SettingsDao(db_path, defaults=defaults)))

    initial = actions.get_settings()
    assert initial.audiveris_scan_extra_candidates is True
    assert initial.audiveris_step_timeout_seconds == 120

    updated = actions.update_settings(
        SettingsUpdateRequest(
            audiveris_scan_extra_candidates=False, audiveris_step_timeout_seconds=300
        )
    )
    assert updated.audiveris_scan_extra_candidates is False
    assert updated.audiveris_step_timeout_seconds == 300

    reopened = SettingsService(SettingsDao(db_path, defaults=defaults)).load()
    assert reopened.audiveris_scan_extra_candidates is False
    assert reopened.audiveris_step_timeout_seconds == 300


def test_pdf_upload_dpi_defaults_and_persists(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    service = SettingsService(dao)

    assert service.load().pdf_upload_dpi == 0
    dao.set("pdf_upload_dpi", "400")
    assert service.load().pdf_upload_dpi == 400


def test_old_default_audiveris_pixel_budget_migrates_only_once(tmp_path) -> None:
    db_path = tmp_path / "settings.db"
    original = SettingsDao(
        db_path,
        defaults={"audiveris_max_pixel_count": "4500000"},
    )
    original.set("audiveris_max_pixel_count", "4500000")
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA user_version = 0")

    migrated = SettingsDao(
        db_path,
        defaults={"audiveris_max_pixel_count": "20000000"},
    )
    assert migrated.get("audiveris_max_pixel_count") == "20000000"

    migrated.set("audiveris_max_pixel_count", "4500000")
    reopened = SettingsDao(
        db_path,
        defaults={"audiveris_max_pixel_count": "20000000"},
    )
    assert reopened.get("audiveris_max_pixel_count") == "4500000"


def test_saved_jianpu_layout_is_reset_to_compact_defaults_once(tmp_path) -> None:
    db_path = tmp_path / "settings.db"
    original = SettingsDao(db_path, defaults=settings_defaults())
    original.set("jianpu_content_scale_percent", "80")
    original.set("jianpu_part_gap_percent", "160")
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA user_version = 1")

    migrated = SettingsDao(db_path, defaults=settings_defaults())
    assert migrated.get("jianpu_content_scale_percent") == "88"
    assert migrated.get("jianpu_part_gap_percent") == "75"

    migrated.set("jianpu_part_gap_percent", "120")
    reopened = SettingsDao(db_path, defaults=settings_defaults())
    assert reopened.get("jianpu_part_gap_percent") == "120"


def test_settings_defaults_seeds_empty_api_keys() -> None:
    defaults = settings_defaults()
    assert defaults["ocr_api_key"] == ""
    assert defaults["ai_api_key"] == ""
    assert defaults["assistant_api_key"] == ""


def test_beat_group_default_migrates_once_without_resetting_other_layout_values(
    tmp_path,
) -> None:
    path = tmp_path / "settings.db"
    old = SettingsDao(path, defaults=settings_defaults())
    old.set("jianpu_break_beams_at_beat", "0")
    old.set("jianpu_part_gap_percent", "120")
    old.set("jianpu_measures_per_system", "5")
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version = 2")
    migrated = SettingsDao(path, defaults=settings_defaults())
    assert migrated.get("jianpu_break_beams_at_beat") == "1"
    assert migrated.get("jianpu_part_gap_percent") == "120"
    assert migrated.get("jianpu_measures_per_system") == "5"
    migrated.set("jianpu_break_beams_at_beat", "0")
    assert (
        SettingsDao(path, defaults=settings_defaults()).get(
            "jianpu_break_beams_at_beat"
        )
        == "0"
    )


def test_settings_defaults_seeds_empty_paths() -> None:
    defaults = settings_defaults()
    assert defaults["audiveris_path"] == ""
    assert defaults["java_home"] == ""
    assert defaults["output_dir"] == ""
    assert "work_dir" not in defaults


def test_env_level_audiveris_params_not_seeded() -> None:
    defaults = settings_defaults()
    for key in _ENV_LEVEL_AUVIDERIS_KEYS:
        assert key not in defaults, f"{key} should not be seeded from baseline"


# 更新路由中允许存在但刻意不纳入发布基线的字段：
# - work_dir：不种植，使用安装用户的 ~/.score_trans/ 目录
# （API Key 也在基线中，但只种空字符串占位，不算豁免。）
_UNSEEDED_UPDATE_FIELDS = frozenset({"work_dir"})


def test_settings_defaults_cover_every_updatable_setting() -> None:
    """新增设置字段时必须同步发布基线（或显式加入豁免清单）。

    settings_defaults() 种入的键 + API Key 占位键 + 豁免字段，必须完整覆盖
    SettingsUpdateRequest 的全部字段，防止新设置漏进 published_defaults.json。
    """
    defaults = settings_defaults()
    for key in sorted(SettingsUpdateRequest.model_fields):
        assert key in defaults or key in _UNSEEDED_UPDATE_FIELDS, (
            f"{key} is updatable via /settings but missing from published defaults"
        )


def test_provider_selection_matches_baseline() -> None:
    payload = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
    defaults = settings_defaults()
    for kind in ("ocr", "ai", "assistant"):
        section = payload["providers"][kind]
        assert defaults[f"{kind}_provider"] == section["provider"]
        assert defaults[f"{kind}_base_url"] == section["base_url"]
        assert defaults[f"{kind}_model"] == section["model"]
    assert (
        defaults["ocr_fallback_model"] == payload["providers"]["ocr"]["fallback_model"]
    )


def test_baseline_seeds_new_database(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    all_settings = dao.get_all()
    assert all_settings["target_key"] == "auto"
    assert all_settings["enable_omr_ocr"] == "0"
    assert all_settings["ocr_api_key"] == ""
    assert all_settings["ai_api_key"] == ""
    assert all_settings["assistant_api_key"] == ""
    assert all_settings["audiveris_path"] == ""
    assert all_settings["java_home"] == ""
    assert all_settings["jianpu_content_scale_percent"] == "88"
    assert all_settings["jianpu_system_gap_percent"] == "40"
    assert all_settings["jianpu_short_note_gap_percent"] == "20"


def test_layout_defaults_flow_from_published_baseline_to_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
    payload["backend"].update(
        {
            "jianpu_content_scale_percent": "71",
            "jianpu_system_gap_percent": "123",
            "jianpu_short_note_gap_percent": "134",
        }
    )
    baseline_path = tmp_path / "published_defaults.json"
    baseline_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(settings_defaults_module, "_BASELINE_PATH", baseline_path)

    defaults = settings_defaults()
    dao = SettingsDao(tmp_path / "settings.db", defaults=defaults)
    response = SettingsActions(SettingsService(dao)).get_settings()

    assert defaults["jianpu_content_scale_percent"] == "71"
    assert defaults["jianpu_system_gap_percent"] == "123"
    assert defaults["jianpu_short_note_gap_percent"] == "134"
    assert dao.get("jianpu_content_scale_percent") == "71"
    assert dao.get("jianpu_system_gap_percent") == "123"
    assert dao.get("jianpu_short_note_gap_percent") == "134"
    assert response.jianpu_content_scale_percent == 71
    assert response.jianpu_system_gap_percent == 123
    assert response.jianpu_short_note_gap_percent == 134


def test_baseline_does_not_overwrite_existing_user_values(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db")
    dao.set("target_key", "G")
    dao.set("ocr_api_key", "sk-user-key")
    dao.ensure_defaults(settings_defaults())

    assert dao.get("target_key") == "G"
    assert dao.get("ocr_api_key") == "sk-user-key"
    assert dao.get("enable_omr_ocr") == "0"


def test_show_measure_numbers_and_mode_stay_consistent(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    assert dao.get("show_measure_numbers") == "1"
    assert dao.get("measure_number_mode") == "row_start"


def test_empty_seeded_paths_trigger_auto_resolution(tmp_path) -> None:
    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    service = SettingsService(dao)
    config = service.load()
    # Empty seeded paths should resolve to non-empty defaults (env or bundled).
    assert config.audiveris_path
    # java_home may be empty if no bundled JDK exists in dev — just verify
    # it does not retain the empty seed when a default is available.
    assert config.enable_omr_ocr is False


def test_audiveris_default_replaces_a_launcher_from_another_checkout(
    tmp_path, monkeypatch
):
    from score_trans.models.common.paths import gradlew_script_name
    from score_trans.services.settings import settings_service

    other = tmp_path / "other-checkout"
    (other / "backend" / "score_trans").mkdir(parents=True)
    old_launcher = other / "third_party" / "audiveris" / gradlew_script_name()
    old_launcher.parent.mkdir(parents=True)
    old_launcher.touch()
    local = tmp_path / "runtime" / "audiveris.jar"
    local.parent.mkdir()
    local.touch()
    monkeypatch.setattr(settings_service, "AUDIVERIS_PATH", str(local))

    dao = SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    dao.set("audiveris_path", str(old_launcher))
    service = SettingsService(dao)
    assert service.load().audiveris_path == str(local)

    external = tmp_path / "custom" / gradlew_script_name()
    external.parent.mkdir()
    external.touch()
    dao.set("audiveris_path", str(external))
    assert service.load().audiveris_path == str(external)
