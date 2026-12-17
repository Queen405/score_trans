from __future__ import annotations

from typing import Any

from ....config.settings import AI_TIMEOUT
from ....models.common.types import ReviewEffort
from ....models.settings.provider_profiles import (
    DEEPSEEK_API_BASE_URL,
    DEEPSEEK_FLASH_MODEL,
    DEEPSEEK_OFFICIAL_IDS,
    DEEPSEEK_OFFICIAL_PROVIDER,
)
from ...settings.api_keys import provider_api_key
from ...settings.provider_profiles import resolve_provider_profile
from ..core.prompts import persisted_ai_settings
from ..core.registry import register_chat_provider, register_provider
from ._chat import OpenAICompatibleChatProvider
from ._vision import OpenAICompatibleVisionTranscriber


class DeepSeekVisionProvider(OpenAICompatibleVisionTranscriber):
    extra_body = {"thinking": {"type": "enabled"}, "reasoning_effort": "max"}

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = AI_TIMEOUT,
        dry_run: bool = False,
    ) -> None:
        # Keep this provider's credentials bound to the official endpoint.
        profile = resolve_provider_profile("ai", DEEPSEEK_OFFICIAL_IDS["ai"])
        self.base_url = DEEPSEEK_API_BASE_URL
        self.model = DEEPSEEK_FLASH_MODEL
        self.api_key = (
            api_key
            if api_key is not None
            else provider_api_key(persisted_ai_settings(), "ai", profile.id)
        )
        self.timeout = timeout
        self.dry_run = dry_run
        self.max_tokens = profile.max_tokens

    def review_options(self, thinking: bool, effort: ReviewEffort) -> dict[str, Any]:
        if not thinking:
            return {"thinking": {"type": "disabled"}}
        return {"thinking": {"type": "enabled"}, "reasoning_effort": effort}


class DeepSeekChatProvider(OpenAICompatibleChatProvider):
    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = AI_TIMEOUT,
    ) -> None:
        profile = resolve_provider_profile(
            "assistant", DEEPSEEK_OFFICIAL_IDS["assistant"]
        )
        self.base_url = DEEPSEEK_API_BASE_URL
        self.model = DEEPSEEK_FLASH_MODEL
        self.api_key = (
            api_key
            if api_key is not None
            else provider_api_key(persisted_ai_settings(), "assistant", profile.id)
        )
        self.timeout = timeout
        self.max_tokens = profile.max_tokens

    def thinking_kwargs(self, enable_thinking: bool | None) -> dict[str, Any]:
        if enable_thinking is None:
            return {}
        if enable_thinking:
            return {"thinking": {"type": "enabled"}, "reasoning_effort": "max"}
        return {"thinking": {"type": "disabled"}}


register_provider(DEEPSEEK_OFFICIAL_PROVIDER, DeepSeekVisionProvider)
register_chat_provider(DEEPSEEK_OFFICIAL_PROVIDER, DeepSeekChatProvider)
