from __future__ import annotations
from ...config.paths import EXPORT_ROOT

import asyncio

from ...config.paths import USER_DATA_ROOT
from ...models.common.types import (
    SUPPORTED_TARGET_KEYS,
    AccidentalMode,
    MeasureNumberMode,
    PolyphonyMode,
    TargetKeyOrAuto,
)
from ...models.render.layout import (
    DEFAULT_DESKTOP_NOTE_FONT,
    DEFAULT_NOTE_WEIGHT,
    MAX_NOTE_WEIGHT,
    MAX_VERTICAL_GAP_PX,
    MIN_NOTE_WEIGHT,
    NoteFont,
)
from ...models.settings.config import ToolConfig
from ...models.settings.provider_profiles import (
    LlmProviderKind,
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
from ..tasks.actions import TaskActions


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

    async def apply_settings(
        self, req: SettingsUpdateRequest, tasks: TaskActions
    ) -> SettingsResponse:
        if (
            req.omr_max_parallel_pages is None
            and req.ai_review_concurrency is None
            and req.ai_review_enabled is None
        ):
            return await asyncio.to_thread(self.update_settings, req)
        runtime = tasks.runtime
        async with runtime.settings_lock:
            settings = await asyncio.to_thread(self.update_settings, req)
            if not settings.ai_review_enabled:
                await tasks.reviews.stop_all()
            tasks.reviews.set_limit(settings.ai_review_concurrency)
            if runtime.limiter is not None:
                await runtime.limiter.set_limit(settings.omr_max_parallel_pages)
            return settings

    def update_settings(self, req: SettingsUpdateRequest) -> SettingsResponse:
        with self.service.update(req) as snapshot:
            return self._response(snapshot)

    def cache_size(self) -> CacheSizeResponse:
        return CacheSizeResponse(
            cache_size_bytes=CacheService(
                cache_dir=self.service.load().work_dir
            ).size_bytes()
        )

    async def clear_cache_when_idle(self, tasks: TaskActions) -> CacheCleanupResponse:
        async with tasks.manager.cache_maintenance():
            return await asyncio.to_thread(self.clear_cache)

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
        config = tool_config(all_settings)
        return SettingsResponse(
            **_notation_settings(all_settings),
            **_provider_fields(all_settings, "ocr", ocr_provider),
            **_provider_fields(all_settings, "ai", ai_provider),
            **_provider_fields(all_settings, "assistant", assistant_provider),
            **_recognition_settings(all_settings, config),
            data_dir=str(USER_DATA_ROOT),
            cache_dir=str(config.work_dir),
            work_dir=str(config.work_dir),
            output_dir=EXPORT_ROOT or all_settings.get("output_dir", ""),
            target_key=_target_key(all_settings.get("target_key")),
            accidental_mode=_accidental_mode(all_settings.get("accidental_mode")),
            polyphony_mode=_polyphony_mode(all_settings.get("polyphony_mode")),
            measure_number_mode=_measure_number_mode(
                all_settings.get("measure_number_mode")
            ),
            enable_omr_ocr=all_settings.get_bool("enable_omr_ocr", False),
        )


def _recognition_settings(
    all_settings: SettingsSnapshot, config: ToolConfig
) -> dict[str, object]:
    return dict(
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
        copista_confidence=config.copista_confidence,
        copista_candidate_floor=config.copista_candidate_floor,
        copista_candidates=config.copista_candidates,
        copista_attention=config.copista_attention,
        audiveris_auto_upscale=all_settings.get_bool("audiveris_auto_upscale", True),
        audiveris_min_image_edge=all_settings.get_int("audiveris_min_image_edge", 2500),
    )


def _notation_settings(values: SettingsSnapshot) -> dict[str, object]:
    """以响应模型声明的默认值还原设置。未设置的像素间距留空，交给相对间距计算。"""
    result: dict[str, object] = {}
    for name, field in SettingsResponse.model_fields.items():
        if not name.startswith(("jianpu_", "ai_review_")):
            continue
        default = field.default
        if name == "jianpu_note_font":
            result[name] = _note_font(values.get(name))
        elif name == "jianpu_note_weight":
            weight = values.get_int(name, DEFAULT_NOTE_WEIGHT)
            result[name] = (
                weight if MIN_NOTE_WEIGHT <= weight <= MAX_NOTE_WEIGHT else default
            )
        elif name.endswith("_gap_px"):
            pixels = values.get_float(name, -1.0)
            if 0 <= pixels <= MAX_VERTICAL_GAP_PX:
                result[name] = pixels
        elif isinstance(default, bool):
            result[name] = values.get_bool(name, default)
        elif isinstance(default, float):
            result[name] = values.get_float(name, default)
        elif isinstance(default, int):
            result[name] = values.get_int(name, default)
    result["ai_review_concurrency"] = values.review_limit()
    result["ai_review_effort"] = values.review_effort()
    return result


def _provider_fields(
    values: SettingsSnapshot, kind: LlmProviderKind, requested: str | None
) -> dict[str, object]:
    """设置页可以预览尚未保存的服务。预览时密钥与端点必须来自同一份配置。"""
    field = f"{kind}_provider"
    saved = resolve_provider_profile_or_default(kind, values.get(field))
    selected = (
        resolve_provider_profile_or_default(kind, requested) if requested else saved
    )
    key = provider_api_key(values, kind, selected.id)
    # OCR 使用已解析的服务 ID，未指定模型时仍能读取用户为默认服务保存的端点。
    endpoint_settings = {**values, field: saved.id} if kind == "ocr" else values
    url, model = provider_endpoint(endpoint_settings, kind, selected)
    return {
        field: selected.id,
        f"{field}_options": [
            LlmProviderOption.model_validate(profile, from_attributes=True)
            for profile in provider_profiles(kind)
        ],
        f"{kind}_api_key_set": bool(key),
        f"{kind}_api_key": key,
        f"{kind}_base_url": url,
        f"{kind}_model": model,
    }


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


def _measure_number_mode(value: str | None) -> MeasureNumberMode:
    if value in {"all", "row_start", "none"}:
        return value
    return "row_start"
