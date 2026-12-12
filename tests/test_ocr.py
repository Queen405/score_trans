import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from PIL import Image
from score_trans.config.settings import OCR_MODEL as DEFAULT_OCR_MODEL
from score_trans.models.common.errors import OCRError
from score_trans.models.score import OCRTextBlock
from score_trans.models.settings.provider_profiles import LlmProviderProfile
from score_trans.services.ocr import providers as ocr_providers
from score_trans.services.ocr.core import is_deepseek_ocr_model
from score_trans.services.ocr.core.text import normalize_text_role
from score_trans.services.ocr.parsing import parse_openai_compatible_response
from score_trans.services.ocr.providers import (
    DashScopeOCRProvider,
    MockOCRProvider,
    OpenAICompatibleOCRProvider,
)
from score_trans.services.ocr.providers import deepseek as deepseek_provider
from score_trans.services.ocr.providers import openai_compatible as completion_provider
from score_trans.services.ocr.providers._http import (
    chat_completions as ocr_chat_completions,
)
from score_trans.utils.env import load_project_env


def test_mock_provider_preserves_text_and_geometry(tmp_path) -> None:
    image = tmp_path / "score.png"
    image.write_bytes(b"fake image")
    provider = MockOCRProvider(
        [OCRTextBlock("Allegro", bbox=(1, 2, 3, 4), confidence=0.9, role="expression")]
    )

    blocks = provider.recognize(image)

    assert [block.text for block in blocks] == ["Allegro"]
    assert blocks[0].bbox == (1, 2, 3, 4)
    assert provider.calls == [image]


def test_explicit_ocr_metronome_incorrectly_tagged_as_measure_number_is_kept() -> None:
    assert normalize_text_role("measure_number", "♩=84") == "expression"
    assert normalize_text_role("measure_number", "84") == "measure_number"


def test_deepseek_official_ocr_uploads_image_and_maps_normalized_coordinates(
    tmp_path, monkeypatch
) -> None:
    image = tmp_path / "score.png"
    Image.new("RGB", (200, 400), "white").save(image)
    endpoint = "https://api.deepseek.com/v1/tools/ocr"

    def post(url, *, headers, data, files, timeout):
        assert url == endpoint
        assert headers == {"Authorization": "Bearer ocr-test-key"}
        assert data == {"purpose": "rich_layout_recognition"}
        assert files["file"][0] == image.name
        assert files["file"][1].read() == image.read_bytes()
        assert timeout >= 180
        text = (
            "<｜ref｜>title<｜/ref｜><｜box｜>[[100, 50, 900, 100]]<｜/box｜>\n# 乐谱标题\n"
            "<|ref|>♩=84<|/ref|><|det|>[[100, 110, 300, 140]]<|/det|>\n"
            "<｜ref｜>text<｜/ref｜><｜box｜>[[0, 250, 500, 300]]<｜/box｜>\n慢慢\n"
            "<｜ref｜>image<｜/ref｜><｜box｜>[[1, 1, 2, 2]]<｜/box｜>\n![](figure.png)"
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            content="\n\n"
            + json.dumps({"pages": [{"text": text, "finish_reason": "stop"}]}),
        )

    monkeypatch.setattr(deepseek_provider.httpx, "post", post)
    blocks = deepseek_provider.DeepSeekOfficialOCRProvider(
        api_key="ocr-test-key"
    ).recognize(image)
    assert [(b.text, b.role, b.bbox) for b in blocks] == [
        ("乐谱标题", "title", (20.0, 20.0, 180.0, 40.0)),
        ("♩=84", "expression", (20.0, 44.0, 60.0, 56.0)),
        ("慢慢", "other", (0.0, 100.0, 100.0, 120.0)),
    ]


def test_deepseek_official_ocr_handles_error_in_successful_http_response(
    tmp_path, monkeypatch
) -> None:
    image = tmp_path / "score.png"
    Image.new("RGB", (20, 10)).save(image)
    monkeypatch.setattr(
        deepseek_provider.httpx,
        "post",
        lambda url, **kwargs: httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"error": {"message": "OCR did not finish in time"}},
        ),
    )
    with pytest.raises(OCRError, match="OCR did not finish in time"):
        deepseek_provider.DeepSeekOfficialOCRProvider(api_key="test-key").recognize(
            image
        )


def test_configured_ocr_provider_constructs_mock_explicitly(monkeypatch) -> None:
    monkeypatch.setattr(
        ocr_providers,
        "configured_settings_dao",
        lambda: SimpleNamespace(get_all=lambda: {"ocr_provider": "test-mock"}),
    )
    monkeypatch.setattr(
        ocr_providers,
        "resolve_provider_profile_or_default",
        lambda *_args: LlmProviderProfile(
            id="test-mock",
            label="测试 Mock",
            provider="mock",
            base_url="mock://local",
            model="mock",
        ),
    )

    provider = ocr_providers.create_configured_ocr_provider()

    assert isinstance(provider, MockOCRProvider)


def test_configured_ocr_provider_rejects_unknown_provider_type(monkeypatch) -> None:
    monkeypatch.setattr(
        ocr_providers,
        "configured_settings_dao",
        lambda: SimpleNamespace(get_all=lambda: {"ocr_provider": "broken"}),
    )
    monkeypatch.setattr(
        ocr_providers,
        "resolve_provider_profile_or_default",
        lambda *_args: LlmProviderProfile(
            id="broken",
            label="未知类型",
            provider="mystery",
            base_url="https://example.test/v1",
            model="mystery-model",
        ),
    )

    with pytest.raises(ValueError, match="mystery"):
        ocr_providers.create_configured_ocr_provider()


def test_dashscope_ocr_uses_configured_temperature(tmp_path, monkeypatch) -> None:
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")
    captured: dict[str, object] = {}

    def fake_chat_completions(**kwargs):
        captured.update(kwargs)
        return '{"text_blocks":[]}'

    monkeypatch.setattr(
        completion_provider,
        "OCR_TEMPERATURE",
        0.42,
        raising=False,
    )
    monkeypatch.setattr(
        completion_provider,
        "chat_completions",
        fake_chat_completions,
    )

    blocks = DashScopeOCRProvider(api_key="test-key").recognize(image)

    assert blocks == []
    assert captured["temperature"] == 0.42
    assert captured["response_format"] == {"type": "json_object"}
    assert captured.get("max_tokens") is None


def test_ocr_provider_dry_run_returns_empty(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        dict,
    )
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")
    provider = OpenAICompatibleOCRProvider(dry_run=True)
    assert provider.recognize(image) == []


def test_ocr_provider_requires_api_key(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        dict,
    )
    monkeypatch.setattr(
        "score_trans.services.ocr.providers.openai_compatible.OCR_API_KEY",
        "",
    )
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")
    provider = OpenAICompatibleOCRProvider()
    with pytest.raises(OCRError, match="OCR API key"):
        provider.recognize(image)


def test_ocr_provider_falls_back_to_env_api_key_when_db_empty(monkeypatch) -> None:
    """When the DAO has no key, the provider uses OCR_API_KEY env fallback."""
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        dict,
    )
    monkeypatch.setattr(
        "score_trans.services.ocr.providers.openai_compatible.OCR_API_KEY",
        "sk-env-fallback",
    )
    provider = OpenAICompatibleOCRProvider()
    assert provider.api_key == "sk-env-fallback"


def test_ocr_provider_prefers_dao_key_over_env(monkeypatch) -> None:
    """A provider-specific DAO key takes priority over the env fallback."""
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        lambda: {"siliconflow_deepseek_ocr_api_key": "sk-dao-specific"},
    )
    monkeypatch.setattr(
        "score_trans.services.ocr.providers.openai_compatible.OCR_API_KEY",
        "sk-env-fallback",
    )
    provider = OpenAICompatibleOCRProvider()
    assert provider.api_key == "sk-dao-specific"


def test_ocr_provider_invokes_langchain_with_correct_params(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        lambda: {"ocr_api_key": "test-key"},
    )
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "choices": [
            {"message": {"content": '{"text_blocks":[{"text":"A","role":"other"}]}'}}
        ]
    }

    with patch("httpx.post", return_value=mock_resp) as mock_post:
        provider = OpenAICompatibleOCRProvider(
            base_url="https://example.test/v1", model="Qwen/Qwen3-VL-8B-Instruct"
        )
        blocks = provider.recognize(image)

    mock_post.assert_called_once()
    assert blocks[0].text == "A"


def test_ocr_chat_completions_reports_empty_choices(monkeypatch) -> None:
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"choices": []}
    monkeypatch.setattr(
        "score_trans.services.ocr.providers._http.httpx.post",
        lambda *args, **kwargs: mock_resp,
    )

    with pytest.raises(ValueError, match="choices"):
        ocr_chat_completions(
            base_url="https://example.test/v1",
            api_key="test-key",
            model="test-model",
            messages=[{"role": "user", "content": "hi"}],
        )


def test_ocr_provider_json_object_for_non_deepseek(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        lambda: {"ocr_api_key": "test-key"},
    )
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '{"text_blocks":[]}'}}]
    }

    with patch("httpx.post", return_value=mock_resp) as mock_post:
        provider = OpenAICompatibleOCRProvider(model="Qwen/Qwen3-VL-8B-Instruct")
        provider.recognize(image)

    _, kwargs = mock_post.call_args
    body = kwargs["json"]
    assert body["response_format"] == {"type": "json_object"}


def test_ocr_provider_fallback_on_useless_blocks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        lambda: {
            "ocr_api_key": "test-key",
            "ocr_model": "deepseek-ai/DeepSeek-OCR",
            "ocr_fallback_model": "Qwen/Qwen3-VL-8B-Instruct",
        },
    )
    image = tmp_path / "score.png"
    image.write_bytes(b"abc")

    call_count = 0

    def fake_post(url, **kwargs):
        nonlocal call_count
        call_count += 1
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.raise_for_status = MagicMock()
        if call_count == 1:
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"text_blocks":[]}'}}]
            }
        else:
            mock_resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": '{"text_blocks":[{"text":"A","role":"other"}]}'
                        }
                    }
                ]
            }
        return mock_resp

    with patch("httpx.post", side_effect=fake_post):
        provider = OpenAICompatibleOCRProvider()
        blocks = provider.recognize(image)

    assert len(blocks) == 1
    assert blocks[0].text == "A"


def test_default_ocr_model_is_deepseek_ocr(monkeypatch) -> None:
    monkeypatch.setattr(
        "score_trans.services.ocr.core.persisted_ocr_settings",
        dict,
    )

    provider = OpenAICompatibleOCRProvider(dry_run=True)

    assert DEFAULT_OCR_MODEL == "deepseek-ai/DeepSeek-OCR"
    assert provider.model == "deepseek-ai/DeepSeek-OCR"
    assert is_deepseek_ocr_model(provider.model)


def test_project_env_loader_populates_missing_values(tmp_path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "SCORE_TRANS_OCR_BASE_URL=https://example.test/v1\n"
        "SCORE_TRANS_OCR_MODEL='deepseek-ai/DeepSeek-OCR'\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("SCORE_TRANS_OCR_BASE_URL", raising=False)
    monkeypatch.delenv("SCORE_TRANS_OCR_MODEL", raising=False)

    load_project_env(env_file)

    assert os.environ["SCORE_TRANS_OCR_BASE_URL"] == "https://example.test/v1"
    assert os.environ["SCORE_TRANS_OCR_MODEL"] == "deepseek-ai/DeepSeek-OCR"


def test_parse_openai_compatible_response_coerces_blocks() -> None:
    response = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"text_blocks":[{"text":"Title","bbox":[0,1,2,3],'
                        '"confidence":"0.95","role":"title"},'
                        '{"text":"118"},'
                        '{"text":"?","role":"unknown"}]}'
                    )
                }
            }
        ]
    }

    blocks = parse_openai_compatible_response(response)

    assert blocks == [
        OCRTextBlock("Title", bbox=(0.0, 1.0, 2.0, 3.0), confidence=0.95, role="title"),
        OCRTextBlock("118", role="measure_number"),
        OCRTextBlock("?", role="other"),
    ]


def test_parse_openai_compatible_response_accepts_common_bbox_aliases() -> None:
    response = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"result":{"items":['
                        '{"content":"Allegro","bbox_2d":[[10,20],[80,20],[80,44],[10,44]],"type":"tempo"},'
                        '{"label":"7","box":{"x":1,"y":2,"w":3,"h":4},"type":"bar_number"}'
                        "]}}"
                    )
                }
            }
        ]
    }

    blocks = parse_openai_compatible_response(response)

    assert blocks == [
        OCRTextBlock("Allegro", bbox=(10.0, 20.0, 80.0, 44.0), role="expression"),
        OCRTextBlock("7", bbox=(1.0, 2.0, 4.0, 6.0), role="measure_number"),
    ]


def test_parse_openai_compatible_response_accepts_plain_text() -> None:
    response = {
        "choices": [
            {
                "message": {
                    "content": (
                        "2. Title: Spring Song\n"
                        "Allegro 1=CAllegro 1=CThe text in the image is black on white.\n"
                        "The text reads:\n"
                        "Title: Spring Song\n"
                        "Allegro 1=C"
                    )
                }
            }
        ]
    }

    blocks = parse_openai_compatible_response(response)

    assert [block.text for block in blocks] == ["Title: Spring Song", "Allegro 1=C"]
    assert blocks[1].role == "expression"


def test_parse_openai_compatible_response_accepts_json_list() -> None:
    response = {"choices": [{"message": {"content": '["Title", "Allegro"]'}}]}

    blocks = parse_openai_compatible_response(response)

    assert [block.text for block in blocks] == ["Title", "Allegro"]
