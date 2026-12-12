from __future__ import annotations

from ...models.common.paths import USER_DATA_ROOT
from ...models.common.types import (
    SUPPORTED_TARGET_KEYS,
    AccidentalMode,
    MeasureNumberMode,
    PolyphonyMode,
    TargetKeyOrAuto,
)
from ...models.render.layout import (
    DEFAULT_CONTENT_SCALE_PERCENT,
    DEFAULT_DESKTOP_NOTE_FONT,
    DEFAULT_FOOTER_PROTECTION_MM,
    DEFAULT_HEADER_GAP_MM,
    DEFAULT_LYRIC_LINE_GAP_PERCENT,
    DEFAULT_LYRIC_NOTE_GAP_PERCENT,
    DEFAULT_MARGIN_BOTTOM_MM,
    DEFAULT_MARGIN_LEFT_MM,
    DEFAULT_MARGIN_RIGHT_MM,
    DEFAULT_MARGIN_TOP_MM,
    DEFAULT_NOTE_WEIGHT,
    DEFAULT_PART_GAP_PERCENT,
    DEFAULT_SYSTEM_GAP_PERCENT,
    DEFAULT_VOICE_GAP_PERCENT,
    MAX_NOTE_WEIGHT,
    MAX_VERTICAL_GAP_PX,
    MIN_NOTE_WEIGHT,
    VERTICAL_GAP_PX_FIELDS,
    NoteFont,
)
from ...models.settings.provider_profiles import (
    DEEPSEEK_OFFICIAL_IDS,
    LlmProviderKind,
    LlmProviderProfile,
)
from ...models.settings.schemas import (
    CacheCleanupResponse,
    CacheSizeResponse,
    LlmProviderOption,
    SettingsResponse,
    SettingsUpdateRequest,
)
from ...models.settings.snapshot import SettingsSnapshot
from ...services.settings.api_keys import provider_api_key
from ...services.settings.provider_profiles import (
    provider_endpoint,
    provider_profiles,
    resolve_provider_profile_or_default,
)
from ...services.settings.settings_service import SettingsService, tool_config
from ...services.storage.cache_service import CacheService


class SettingsActions:
    def __init__(self, service: SettingsService | None = None) -> None:
        self.service = service or SettingsService()

    def get_settings(
        self,
        *,
        ocr_provider: str | None = None,
        ai_provider: str | None = None,
        assistant_provider: str | None = None,
    ) -> SettingsResponse:
        return self._response(
            self.service.get_all(),
            ocr_provider=ocr_provider,
            ai_provider=ai_provider,
            assistant_provider=assistant_provider,
        )

    def update_settings(self, req: SettingsUpdateRequest) -> SettingsResponse:
        with self.service.update(req) as snapshot:
            return self._response(snapshot)

    def cache_size(self) -> CacheSizeResponse:
        return CacheSizeResponse(
            cache_size_bytes=CacheService(
                cache_dir=self.service.load().work_dir
            ).size_bytes()
        )

    def clear_cache(self) -> CacheCleanupResponse:
        result = CacheService(cache_dir=self.service.load().work_dir).clear()
        return CacheCleanupResponse(
            cache_dir=str(result.cache_dir),
            before_bytes=result.before_bytes,
            after_bytes=result.after_bytes,
            freed_bytes=result.freed_bytes,
            removed_items=result.removed_items,
            preserved_uploads=result.preserved_uploads,
        )

    @staticmethod
    def _response(
        all_settings: SettingsSnapshot,
        *,
        ocr_provider: str | None = None,
        ai_provider: str | None = None,
        assistant_provider: str | None = None,
    ) -> SettingsResponse:
        note_font = _note_font(all_settings.get("jianpu_note_font"))
        default_weight = DEFAULT_NOTE_WEIGHT
        note_weight = all_settings.get_int("jianpu_note_weight", default_weight)
        if not MIN_NOTE_WEIGHT <= note_weight <= MAX_NOTE_WEIGHT:
            note_weight = default_weight
        saved_ocr_profile = resolve_provider_profile_or_default(
            "ocr", all_settings.get("ocr_provider")
        )
        saved_ai_profile = resolve_provider_profile_or_default(
            "ai", all_settings.get("ai_provider")
        )
        saved_assistant_profile = resolve_provider_profile_or_default(
            "assistant",
            all_settings.get("assistant_provider"),
        )
        ocr_profile = resolve_provider_profile_or_default(
            "ocr", ocr_provider or saved_ocr_profile.id
        )
        ai_profile = resolve_provider_profile_or_default(
            "ai", ai_provider or saved_ai_profile.id
        )
        assistant_profile = resolve_provider_profile_or_default(
            "assistant",
            assistant_provider or saved_assistant_profile.id,
        )
        ocr_api_key = provider_api_key(all_settings, "ocr", ocr_profile.id)
        ai_api_key = provider_api_key(all_settings, "ai", ai_profile.id)
        assistant_api_key = provider_api_key(
            all_settings, "assistant", assistant_profile.id
        )
        ocr_base_url, ocr_model = _provider_endpoint(
            "ocr",
            ocr_profile,
            saved_ocr_profile,
            all_settings,
        )
        ai_base_url, ai_model = provider_endpoint(all_settings, "ai", ai_profile)
        assistant_base_url, assistant_model = provider_endpoint(
            all_settings, "assistant", assistant_profile
        )
        config = tool_config(all_settings)
        measure_number_mode = _measure_number_mode(
            all_settings.get("measure_number_mode"),
            all_settings.get_bool("show_measure_numbers", True),
        )
        vertical_gap_pixels = {}
        for field in VERTICAL_GAP_PX_FIELDS:
            key = f"jianpu_{field}"
            value = all_settings.get_float(key, -1.0)
            if 0 <= value <= MAX_VERTICAL_GAP_PX:
                vertical_gap_pixels[key] = value
        return SettingsResponse(
            **vertical_gap_pixels,
            audiveris_path=config.audiveris_path,
            java_home=config.java_home,
            audiveris_max_heap=all_settings.get("audiveris_max_heap", "3g"),
            omr_max_parallel_pages=all_settings.omr_max_parallel_pages(),
            audiveris_max_pixel_count=all_settings.get(
                "audiveris_max_pixel_count", "20000000"
            ),
            audiveris_scan_extra_candidates=config.audiveris_scan_extra_candidates,
            audiveris_step_timeout_seconds=config.audiveris_step_timeout_seconds,
            audiveris_binarization_threshold=all_settings.get_int(
                "audiveris_binarization_threshold", 0
            ),
            pdf_upload_dpi=all_settings.get_int("pdf_upload_dpi", 0),
            audiveris_auto_upscale=all_settings.get_bool(
                "audiveris_auto_upscale", True
            ),
            audiveris_min_image_edge=all_settings.get_int(
                "audiveris_min_image_edge", 2500
            ),
            data_dir=str(USER_DATA_ROOT),
            cache_dir=str(config.work_dir),
            work_dir=str(config.work_dir),
            output_dir=all_settings.get("output_dir", ""),
            target_key=_target_key(all_settings.get("target_key")),
            accidental_mode=_accidental_mode(all_settings.get("accidental_mode")),
            polyphony_mode=_polyphony_mode(all_settings.get("polyphony_mode")),
            show_measure_numbers=measure_number_mode != "none",
            measure_number_mode=measure_number_mode,
            jianpu_syntax_highlight=all_settings.get_bool(
                "jianpu_syntax_highlight", True
            ),
            jianpu_measure_duration_check=all_settings.get_bool(
                "jianpu_measure_duration_check", True
            ),
            jianpu_auto_transpose=all_settings.get_bool("jianpu_auto_transpose", True),
            jianpu_content_scale_percent=all_settings.get_int(
                "jianpu_content_scale_percent", DEFAULT_CONTENT_SCALE_PERCENT
            ),
            jianpu_system_gap_percent=all_settings.get_int(
                "jianpu_system_gap_percent", DEFAULT_SYSTEM_GAP_PERCENT
            ),
            jianpu_short_note_gap_percent=all_settings.get_int(
                "jianpu_short_note_gap_percent", 20
            ),
            jianpu_beat_gap_percent=all_settings.get_int(
                "jianpu_beat_gap_percent", 100
            ),
            jianpu_balance_systems=all_settings.get_bool(
                "jianpu_balance_systems", True
            ),
            jianpu_break_beams_at_beat=all_settings.get_bool(
                "jianpu_break_beams_at_beat", True
            ),
            jianpu_measures_per_system=all_settings.get_int(
                "jianpu_measures_per_system", 0
            ),
            jianpu_margin_top_mm=all_settings.get_float(
                "jianpu_margin_top_mm", DEFAULT_MARGIN_TOP_MM
            ),
            jianpu_margin_bottom_mm=all_settings.get_float(
                "jianpu_margin_bottom_mm", DEFAULT_MARGIN_BOTTOM_MM
            ),
            jianpu_margin_left_mm=all_settings.get_float(
                "jianpu_margin_left_mm", DEFAULT_MARGIN_LEFT_MM
            ),
            jianpu_margin_right_mm=all_settings.get_float(
                "jianpu_margin_right_mm", DEFAULT_MARGIN_RIGHT_MM
            ),
            jianpu_header_gap_mm=all_settings.get_float(
                "jianpu_header_gap_mm", DEFAULT_HEADER_GAP_MM
            ),
            jianpu_footer_protection_mm=all_settings.get_float(
                "jianpu_footer_protection_mm", DEFAULT_FOOTER_PROTECTION_MM
            ),
            jianpu_note_font=note_font,
            jianpu_note_weight=note_weight,
            jianpu_note_size_percent=all_settings.get_int(
                "jianpu_note_size_percent", 100
            ),
            jianpu_lyric_size_percent=all_settings.get_int(
                "jianpu_lyric_size_percent", 100
            ),
            jianpu_title_size_percent=all_settings.get_int(
                "jianpu_title_size_percent", 100
            ),
            jianpu_annotation_size_percent=all_settings.get_int(
                "jianpu_annotation_size_percent", 100
            ),
            jianpu_part_gap_percent=all_settings.get_int(
                "jianpu_part_gap_percent", DEFAULT_PART_GAP_PERCENT
            ),
            jianpu_voice_gap_percent=all_settings.get_int(
                "jianpu_voice_gap_percent", DEFAULT_VOICE_GAP_PERCENT
            ),
            jianpu_lyric_line_gap_percent=all_settings.get_int(
                "jianpu_lyric_line_gap_percent", DEFAULT_LYRIC_LINE_GAP_PERCENT
            ),
            jianpu_lyric_note_gap_percent=all_settings.get_int(
                "jianpu_lyric_note_gap_percent", DEFAULT_LYRIC_NOTE_GAP_PERCENT
            ),
            enable_omr_ocr=all_settings.get_bool("enable_omr_ocr", False),
            ocr_provider=ocr_profile.id,
            ocr_provider_options=_provider_options("ocr"),
            ocr_api_key_set=bool(ocr_api_key),
            ocr_api_key=ocr_api_key,
            ocr_base_url=ocr_base_url,
            ocr_model=ocr_model,
            ai_provider=ai_profile.id,
            ai_provider_options=_provider_options("ai"),
            ai_api_key_set=bool(ai_api_key),
            ai_api_key=ai_api_key,
            ai_base_url=ai_base_url,
            ai_model=ai_model,
            assistant_provider=assistant_profile.id,
            assistant_provider_options=_provider_options("assistant"),
            assistant_api_key_set=bool(assistant_api_key),
            assistant_api_key=assistant_api_key,
            assistant_base_url=assistant_base_url,
            assistant_model=assistant_model,
        )


def _provider_options(kind: LlmProviderKind) -> list[LlmProviderOption]:
    return [
        LlmProviderOption(
            id=profile.id,
            label=profile.label,
            provider=profile.provider,
            base_url=profile.base_url,
            model=profile.model,
            description=profile.description,
        )
        for profile in provider_profiles(kind)
    ]


def _provider_endpoint(
    kind: LlmProviderKind,
    profile: LlmProviderProfile,
    saved_profile: LlmProviderProfile,
    settings: dict[str, str],
) -> tuple[str, str]:
    if profile.id == DEEPSEEK_OFFICIAL_IDS[kind] or profile.id != saved_profile.id:
        return profile.base_url, profile.model
    return (
        settings.get(f"{kind}_base_url") or profile.base_url,
        settings.get(f"{kind}_model") or profile.model,
    )


def _accidental_mode(value: str | None) -> AccidentalMode:
    if value in {"auto", "sharp", "flat"}:
        return value
    return "auto"


def _note_font(value: str | None) -> NoteFont:
    if value == "arimo" or value == "noto-serif" or value == "arial":
        return value
    return DEFAULT_DESKTOP_NOTE_FONT


def _polyphony_mode(value: str | None) -> PolyphonyMode:
    if value in {"auto", "preserve", "flatten"}:
        return value
    return "auto"


def _target_key(value: str | None) -> TargetKeyOrAuto:
    if value == "auto":
        return "auto"
    if value in SUPPORTED_TARGET_KEYS:
        return value
    return "auto"


def _measure_number_mode(
    value: str | None, show_measure_numbers: bool
) -> MeasureNumberMode:
    if value in {"all", "row_start", "none"}:
        return value
    return "row_start" if show_measure_numbers else "none"
