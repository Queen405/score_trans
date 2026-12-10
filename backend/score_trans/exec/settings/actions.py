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
    DEFAULT_PART_GAP_PERCENT,
    DEFAULT_DESKTOP_NOTE_FONT,
    MAX_NOTE_WEIGHT,
    MIN_NOTE_WEIGHT,
    legacy_note_weight,
    NoteFont,
    DEFAULT_SYSTEM_GAP_PERCENT,
    DEFAULT_VOICE_GAP_PERCENT,
    DEFAULT_LYRIC_LINE_GAP_PERCENT,
    DEFAULT_LYRIC_NOTE_GAP_PERCENT,
    DEFAULT_FOOTER_PROTECTION_MM,
    DEFAULT_HEADER_GAP_MM,
    DEFAULT_MARGIN_BOTTOM_MM,
    DEFAULT_MARGIN_LEFT_MM,
    DEFAULT_MARGIN_RIGHT_MM,
    DEFAULT_MARGIN_TOP_MM,
    MAX_VERTICAL_GAP_PX,
    VERTICAL_GAP_PX_FIELDS,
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
from ...services.settings.api_keys import provider_api_key, provider_api_key_name
from ...services.settings.provider_profiles import (
    provider_endpoint,
    provider_profiles,
    resolve_provider_profile,
    resolve_provider_profile_or_default,
)
from ...services.settings.settings_service import SettingsService
from ...services.storage import CacheService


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
            ocr_provider=ocr_provider,
            ai_provider=ai_provider,
            assistant_provider=assistant_provider,
        )

    def update_settings(self, req: SettingsUpdateRequest) -> SettingsResponse:
        config = self.service.load()
        if req.audiveris_path is not None:
            self.service.set("audiveris_path", req.audiveris_path)
            config.audiveris_path = req.audiveris_path

        if req.java_home is not None:
            self.service.set("java_home", req.java_home)
            config.java_home = req.java_home

        if req.audiveris_max_heap is not None:
            self.service.set("audiveris_max_heap", req.audiveris_max_heap)

        if req.audiveris_max_pixel_count is not None:
            self.service.set("audiveris_max_pixel_count", req.audiveris_max_pixel_count)

        if req.audiveris_scan_extra_candidates is not None:
            self.service.set(
                "audiveris_scan_extra_candidates",
                "1" if req.audiveris_scan_extra_candidates else "0",
            )

        if req.audiveris_step_timeout_seconds is not None:
            self.service.set(
                "audiveris_step_timeout_seconds",
                str(req.audiveris_step_timeout_seconds),
            )

        if req.audiveris_binarization_threshold is not None:
            self.service.set(
                "audiveris_binarization_threshold",
                str(req.audiveris_binarization_threshold),
            )

        if req.pdf_upload_dpi is not None:
            self.service.set("pdf_upload_dpi", str(req.pdf_upload_dpi))

        if req.audiveris_auto_upscale is not None:
            self.service.set(
                "audiveris_auto_upscale",
                "1" if req.audiveris_auto_upscale else "0",
            )

        if req.audiveris_min_image_edge is not None:
            self.service.set(
                "audiveris_min_image_edge", str(req.audiveris_min_image_edge)
            )

        if req.output_dir is not None:
            self.service.set("output_dir", req.output_dir)

        if req.target_key is not None:
            self.service.set("target_key", req.target_key)

        if req.accidental_mode is not None:
            self.service.set("accidental_mode", req.accidental_mode)

        if req.polyphony_mode is not None:
            self.service.set("polyphony_mode", req.polyphony_mode)

        if req.show_measure_numbers is not None:
            self.service.set(
                "show_measure_numbers", "1" if req.show_measure_numbers else "0"
            )
            if req.measure_number_mode is None:
                self.service.set(
                    "measure_number_mode",
                    "all" if req.show_measure_numbers else "none",
                )

        if req.measure_number_mode is not None:
            self.service.set("measure_number_mode", req.measure_number_mode)
            self.service.set(
                "show_measure_numbers",
                "0" if req.measure_number_mode == "none" else "1",
            )

        if req.jianpu_syntax_highlight is not None:
            self.service.set(
                "jianpu_syntax_highlight",
                "1" if req.jianpu_syntax_highlight else "0",
            )

        if req.jianpu_measure_duration_check is not None:
            self.service.set(
                "jianpu_measure_duration_check",
                "1" if req.jianpu_measure_duration_check else "0",
            )

        if req.jianpu_auto_transpose is not None:
            self.service.set(
                "jianpu_auto_transpose",
                "1" if req.jianpu_auto_transpose else "0",
            )

        for key in (
            "jianpu_content_scale_percent",
            "jianpu_system_gap_percent",
            "jianpu_short_note_gap_percent",
            "jianpu_beat_gap_percent",
            "jianpu_measures_per_system",
            "jianpu_margin_top_mm",
            "jianpu_margin_bottom_mm",
            "jianpu_margin_left_mm",
            "jianpu_margin_right_mm",
            "jianpu_header_gap_mm",
            "jianpu_footer_protection_mm",
            "jianpu_note_font",
            "jianpu_note_size_percent",
            "jianpu_lyric_size_percent",
            "jianpu_title_size_percent",
            "jianpu_annotation_size_percent",
            "jianpu_part_gap_percent",
            "jianpu_voice_gap_percent",
            "jianpu_lyric_line_gap_percent",
            "jianpu_lyric_note_gap_percent",
            *(f"jianpu_{key}" for key in VERTICAL_GAP_PX_FIELDS),
        ):
            value = getattr(req, key)
            if value is not None:
                self.service.set(key, str(value))

        if req.jianpu_note_weight is not None:
            self.service.set("jianpu_note_weight", str(req.jianpu_note_weight))
        elif req.jianpu_note_bold is not None:
            font = req.jianpu_note_font or _note_font(
                self.service.get_all().get("jianpu_note_font")
            )
            self.service.set(
                "jianpu_note_weight",
                str(legacy_note_weight(font, req.jianpu_note_bold)),
            )

        if req.jianpu_balance_systems is not None:
            self.service.set(
                "jianpu_balance_systems", "1" if req.jianpu_balance_systems else "0"
            )

        if req.jianpu_break_beams_at_beat is not None:
            self.service.set(
                "jianpu_break_beams_at_beat",
                "1" if req.jianpu_break_beams_at_beat else "0",
            )

        if req.enable_omr_ocr is not None:
            self.service.set(
                "enable_omr_ocr",
                "1" if req.enable_omr_ocr else "0",
            )

        if req.work_dir is not None:
            self.service.set("work_dir", req.work_dir)

        if req.ocr_provider is not None:
            self._set_provider("ocr", req.ocr_provider)

        if req.ai_provider is not None:
            self._set_provider("ai", req.ai_provider)

        if req.assistant_provider is not None:
            self._set_provider("assistant", req.assistant_provider)

        for kind in ("ocr", "ai", "assistant"):
            base_url = getattr(req, f"{kind}_base_url")
            model = getattr(req, f"{kind}_model")
            if base_url is not None:
                self.service.set(f"{kind}_base_url", base_url)
            if model is not None:
                self.service.set(f"{kind}_model", model)

        if req.ocr_api_key is not None:
            self._set_api_key("ocr", self._current_provider_id("ocr"), req.ocr_api_key)

        if req.ai_api_key is not None:
            self._set_api_key("ai", self._current_provider_id("ai"), req.ai_api_key)

        if req.assistant_api_key is not None:
            self._set_api_key(
                "assistant",
                self._current_provider_id("assistant"),
                req.assistant_api_key,
            )

        if req.omr_max_parallel_pages is not None:
            self.service.set("omr_max_parallel_pages", str(req.omr_max_parallel_pages))

        return self._response()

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

    def _current_provider_id(self, kind: LlmProviderKind) -> str:
        return self.service.get_all().get(f"{kind}_provider", "")

    def _migrate_kind_api_key(self, kind: LlmProviderKind, provider_id: str) -> None:
        if not provider_id or provider_id == DEEPSEEK_OFFICIAL_IDS[kind]:
            return
        if kind != "ocr" and provider_id not in {
            profile.id for profile in provider_profiles(kind)
        }:
            return
        all_settings = self.service.get_all()
        key = all_settings.get(f"{kind}_api_key", "")
        provider_key_name = provider_api_key_name(provider_id)
        if key and not all_settings.get(provider_key_name, ""):
            self.service.set(provider_key_name, key)

    def _sync_kind_api_key(self, kind: LlmProviderKind, provider_id: str) -> None:
        all_settings = self.service.get_all()
        self.service.set(
            f"{kind}_api_key", all_settings.get(provider_api_key_name(provider_id), "")
        )

    def _set_api_key(self, kind: LlmProviderKind, provider_id: str, key: str) -> None:
        if kind != "ocr":
            profile = resolve_provider_profile_or_default(kind, provider_id)
            if profile.id != provider_id:
                self._set_provider(kind, profile.id)
                provider_id = profile.id
        if provider_id:
            self.service.set(provider_api_key_name(provider_id), key)
        self.service.set(f"{kind}_api_key", key)

    def _set_provider(
        self, kind: LlmProviderKind, provider_id: str
    ) -> LlmProviderProfile:
        profile = resolve_provider_profile(kind, provider_id)
        self._migrate_kind_api_key(kind, self._current_provider_id(kind))
        prefix = kind
        self.service.set(f"{prefix}_provider", profile.id)
        self.service.set(f"{prefix}_base_url", profile.base_url)
        self.service.set(f"{prefix}_model", profile.model)
        if kind == "ocr":
            self.service.set("ocr_fallback_model", profile.fallback_model)
        self._sync_kind_api_key(kind, profile.id)
        return profile

    def _response(
        self,
        *,
        ocr_provider: str | None = None,
        ai_provider: str | None = None,
        assistant_provider: str | None = None,
    ) -> SettingsResponse:
        all_settings = self.service.get_all()
        note_font = _note_font(all_settings.get("jianpu_note_font"))
        default_weight = legacy_note_weight(note_font, True)
        note_weight = self.service.get_int("jianpu_note_weight", default_weight)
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
        config = self.service.load()
        measure_number_mode = _measure_number_mode(
            all_settings.get("measure_number_mode"),
            self.service.get_bool("show_measure_numbers", True),
        )
        vertical_gap_pixels = {}
        for field in VERTICAL_GAP_PX_FIELDS:
            key = f"jianpu_{field}"
            value = self.service.get_float(key, -1.0)
            if 0 <= value <= MAX_VERTICAL_GAP_PX:
                vertical_gap_pixels[key] = value
        return SettingsResponse(
            **vertical_gap_pixels,
            audiveris_path=config.audiveris_path,
            java_home=config.java_home,
            audiveris_max_heap=all_settings.get("audiveris_max_heap", "3g"),
            omr_max_parallel_pages=self.service.omr_max_parallel_pages(),
            audiveris_max_pixel_count=all_settings.get(
                "audiveris_max_pixel_count", "20000000"
            ),
            audiveris_scan_extra_candidates=config.audiveris_scan_extra_candidates,
            audiveris_step_timeout_seconds=config.audiveris_step_timeout_seconds,
            audiveris_binarization_threshold=self.service.get_int(
                "audiveris_binarization_threshold", 0
            ),
            pdf_upload_dpi=self.service.get_int("pdf_upload_dpi", 0),
            audiveris_auto_upscale=self.service.get_bool(
                "audiveris_auto_upscale", True
            ),
            audiveris_min_image_edge=self.service.get_int(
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
            jianpu_syntax_highlight=self.service.get_bool(
                "jianpu_syntax_highlight", True
            ),
            jianpu_measure_duration_check=self.service.get_bool(
                "jianpu_measure_duration_check", True
            ),
            jianpu_auto_transpose=self.service.get_bool("jianpu_auto_transpose", True),
            jianpu_content_scale_percent=self.service.get_int(
                "jianpu_content_scale_percent", DEFAULT_CONTENT_SCALE_PERCENT
            ),
            jianpu_system_gap_percent=self.service.get_int(
                "jianpu_system_gap_percent", DEFAULT_SYSTEM_GAP_PERCENT
            ),
            jianpu_short_note_gap_percent=self.service.get_int(
                "jianpu_short_note_gap_percent", 20
            ),
            jianpu_beat_gap_percent=self.service.get_int(
                "jianpu_beat_gap_percent", 100
            ),
            jianpu_balance_systems=self.service.get_bool(
                "jianpu_balance_systems", True
            ),
            jianpu_break_beams_at_beat=self.service.get_bool(
                "jianpu_break_beams_at_beat", True
            ),
            jianpu_measures_per_system=self.service.get_int(
                "jianpu_measures_per_system", 0
            ),
            jianpu_margin_top_mm=self.service.get_float(
                "jianpu_margin_top_mm", DEFAULT_MARGIN_TOP_MM
            ),
            jianpu_margin_bottom_mm=self.service.get_float(
                "jianpu_margin_bottom_mm", DEFAULT_MARGIN_BOTTOM_MM
            ),
            jianpu_margin_left_mm=self.service.get_float(
                "jianpu_margin_left_mm", DEFAULT_MARGIN_LEFT_MM
            ),
            jianpu_margin_right_mm=self.service.get_float(
                "jianpu_margin_right_mm", DEFAULT_MARGIN_RIGHT_MM
            ),
            jianpu_header_gap_mm=self.service.get_float(
                "jianpu_header_gap_mm", DEFAULT_HEADER_GAP_MM
            ),
            jianpu_footer_protection_mm=self.service.get_float(
                "jianpu_footer_protection_mm", DEFAULT_FOOTER_PROTECTION_MM
            ),
            jianpu_note_font=note_font,
            jianpu_note_weight=note_weight,
            jianpu_note_bold=note_weight > MIN_NOTE_WEIGHT,
            jianpu_note_size_percent=self.service.get_int(
                "jianpu_note_size_percent", 100
            ),
            jianpu_lyric_size_percent=self.service.get_int(
                "jianpu_lyric_size_percent", 100
            ),
            jianpu_title_size_percent=self.service.get_int(
                "jianpu_title_size_percent", 100
            ),
            jianpu_annotation_size_percent=self.service.get_int(
                "jianpu_annotation_size_percent", 100
            ),
            jianpu_part_gap_percent=self.service.get_int(
                "jianpu_part_gap_percent", DEFAULT_PART_GAP_PERCENT
            ),
            jianpu_voice_gap_percent=self.service.get_int(
                "jianpu_voice_gap_percent", DEFAULT_VOICE_GAP_PERCENT
            ),
            jianpu_lyric_line_gap_percent=self.service.get_int(
                "jianpu_lyric_line_gap_percent", DEFAULT_LYRIC_LINE_GAP_PERCENT
            ),
            jianpu_lyric_note_gap_percent=self.service.get_int(
                "jianpu_lyric_note_gap_percent", DEFAULT_LYRIC_NOTE_GAP_PERCENT
            ),
            enable_omr_ocr=self.service.get_bool("enable_omr_ocr", False),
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
    return "all" if show_measure_numbers else "none"
