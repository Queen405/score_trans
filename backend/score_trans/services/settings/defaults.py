from __future__ import annotations

import json
from threading import Lock

from ...config.paths import SETTINGS_DB

from ...dao.settings.settings_dao import SettingsDao
from ...config import CONFIG_DIR
from ...models.render.layout import VERTICAL_GAP_PX_FIELDS

_BASELINE_PATH = CONFIG_DIR / "published_defaults.json"
_SUPPORTED_VERSION = 1

_BACKEND_STRING_KEYS: tuple[str, ...] = (
    "audiveris_max_heap",
    "omr_max_parallel_pages",
    "audiveris_max_pixel_count",
    "audiveris_scan_extra_candidates",
    "audiveris_step_timeout_seconds",
    "audiveris_binarization_threshold",
    "pdf_upload_dpi",
    "copista_confidence",
    "copista_candidate_floor",
    "copista_candidates",
    "copista_attention",
    "audiveris_auto_upscale",
    "audiveris_min_image_edge",
    "target_key",
    "accidental_mode",
    "polyphony_mode",
    "measure_number_mode",
    "ai_review_enabled",
    "ai_review_thinking",
    "ai_review_effort",
    "ai_review_concurrency",
    "jianpu_syntax_highlight",
    "jianpu_measure_duration_check",
    "jianpu_content_scale_percent",
    "jianpu_system_gap_percent",
    "jianpu_short_note_gap_percent",
    "jianpu_beat_gap_percent",
    "jianpu_break_beams_at_beat",
    "jianpu_balance_systems",
    "jianpu_page_fill_percent",
    "jianpu_measures_per_system",
    "jianpu_margin_top_mm",
    "jianpu_margin_bottom_mm",
    "jianpu_margin_left_mm",
    "jianpu_margin_right_mm",
    "jianpu_header_gap_mm",
    "jianpu_footer_protection_mm",
    "jianpu_note_font",
    "jianpu_note_weight",
    "jianpu_note_size_percent",
    "jianpu_lyric_size_percent",
    "jianpu_title_size_percent",
    "jianpu_annotation_size_percent",
    "jianpu_part_gap_percent",
    "jianpu_voice_gap_percent",
    "jianpu_lyric_line_gap_percent",
    "jianpu_lyric_note_gap_percent",
    *(f"jianpu_{key}" for key in VERTICAL_GAP_PX_FIELDS),
    "enable_omr_ocr",
    "output_dir",
    "jianpu_auto_transpose",
)


def _load_published_defaults() -> dict:
    path = _BASELINE_PATH
    if not path.is_file():
        raise ValueError(
            f"published_defaults.json not found at {path}; "
            "the application cannot determine installation defaults."
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"published_defaults.json is invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise TypeError("published_defaults.json must be a JSON object")
    version = payload.get("version")
    if version != _SUPPORTED_VERSION:
        raise ValueError(
            f"published_defaults.json version {version!r} is unsupported; "
            f"expected version {_SUPPORTED_VERSION}."
        )
    return payload


def _require_str(section: dict, field: str, context: str) -> str:
    value = section.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(
            f"published_defaults.json {context}.{field} must be a non-empty string"
        )
    return value


def _require_backend_str(section: dict, field: str) -> str:
    value = section.get(field)
    if not isinstance(value, str):
        raise TypeError(f"published_defaults.json backend.{field} must be a string")
    return value


def settings_defaults() -> dict[str, str]:
    payload = _load_published_defaults()
    backend = payload.get("backend")
    if not isinstance(backend, dict):
        raise TypeError("published_defaults.json must contain a 'backend' object")
    providers = payload.get("providers")
    if not isinstance(providers, dict):
        raise TypeError("published_defaults.json must contain a 'providers' object")

    defaults: dict[str, str] = {}

    for key in _BACKEND_STRING_KEYS:
        defaults[key] = _require_backend_str(backend, key)

    for kind in ("ocr", "ai", "assistant"):
        section = providers.get(kind)
        if not isinstance(section, dict):
            raise TypeError(
                f"published_defaults.json providers.{kind} must be an object"
            )
        defaults[f"{kind}_provider"] = _require_str(
            section, "provider", f"providers.{kind}"
        )
        defaults[f"{kind}_base_url"] = _require_str(
            section, "base_url", f"providers.{kind}"
        )
        defaults[f"{kind}_model"] = _require_str(section, "model", f"providers.{kind}")

    ocr_section = providers["ocr"]
    defaults["ocr_fallback_model"] = _require_str(
        ocr_section, "fallback_model", "providers.ocr"
    )

    # Paths: always empty seeds — auto-resolution handles them at runtime
    # via _resolve_existing_path / _default_* in SettingsService.
    defaults["audiveris_path"] = ""
    defaults["java_home"] = ""

    # API keys: always empty seeds — never inherit from environment.
    # OCR providers fall back to OCR_API_KEY env at runtime; AI/assistant
    # providers already fall back to AI_API_KEY / ASSISTANT_API_KEY env.
    defaults["ocr_api_key"] = ""
    defaults["ai_api_key"] = ""
    defaults["assistant_api_key"] = ""

    return defaults


_settings: SettingsDao | None = None
_settings_lock = Lock()


def configured_settings_dao() -> SettingsDao:
    """首次初始化与补充新版默认项共用同一保护，已保存的用户选择不会被覆盖。"""
    global _settings
    defaults = settings_defaults()
    with _settings_lock:
        if _settings is None:
            _settings = SettingsDao(SETTINGS_DB, defaults=defaults)
        elif any(
            _settings.defaults.get(key) != value for key, value in defaults.items()
        ):
            _settings.ensure_defaults(defaults)
        return _settings
