from __future__ import annotations

from score_trans.config.settings import OCR_API_KEY
from score_trans.models.common.errors import OCRError
from score_trans.models.settings.provider_profiles import DEEPSEEK_OFFICIAL_IDS
from score_trans.services.ocr.core.utils import persisted_ocr_settings
from score_trans.services.settings.api_keys import provider_api_key
from score_trans.services.settings.provider_profiles import (
    resolve_provider_profile_or_default,
)


def ensure_ocr_api_key_or_raise() -> None:
    """Raise ``OCRError`` when the configured OCR provider has no API key.

    Mirrors the key resolution in ``OpenAICompatibleOCRProvider`` /
    ``DashScopeOCRProvider`` so callers can preflight before scheduling a
    background task. The mock provider is exempted.
    """
    persisted = persisted_ocr_settings()
    profile = resolve_provider_profile_or_default("ocr", persisted.get("ocr_provider"))
    if profile.provider == "mock":
        return
    key = provider_api_key(persisted, "ocr", profile.id) or (
        "" if profile.id == DEEPSEEK_OFFICIAL_IDS["ocr"] else OCR_API_KEY
    )
    if not key:
        raise OCRError("OCR API key not configured. Set it in Settings.")
