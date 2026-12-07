"""SenseNova (商汤) vision and chat providers."""

from __future__ import annotations

from typing import Any

from ....config.settings import AI_API_KEY
from ...settings.api_keys import provider_api_key
from ...settings.provider_profiles import resolve_provider_profile_or_default
from ..core.prompts import persisted_ai_settings
from ..core.registry import register_chat_provider, register_provider
from ._chat import OpenAICompatibleChatProvider
from ._vision import OpenAICompatibleVisionTranscriber

_VISION_BASE_URL = "https://token.sensenova.cn/v1"
_VISION_DEFAULT_MODEL = "sensenova-6.8-flash"
_VISION_TIMEOUT = 180.0
_MAX_REASONING_EFFORT = "max"


class SenseNovaVisionProvider(OpenAICompatibleVisionTranscriber):
    """商汤 SenseNova 6.8 Flash — 视觉转写使用最高思考档位。"""

    extra_body: dict[str, Any] = {"reasoning_effort": _MAX_REASONING_EFFORT}

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = _VISION_TIMEOUT,
        dry_run: bool = False,
    ) -> None:
        persisted = persisted_ai_settings()
        profile = resolve_provider_profile_or_default(
            "ai", persisted.get("ai_provider")
        )
        profile_matches = profile.provider == "sensenova"
        self.base_url = (
            base_url
            or (profile.base_url if profile_matches else "")
            or _VISION_BASE_URL
        ).rstrip("/")
        self.model = (
            model or (profile.model if profile_matches else "") or _VISION_DEFAULT_MODEL
        )
        self.api_key = (
            api_key
            if api_key is not None
            else provider_api_key(persisted, "ai", profile.id) or AI_API_KEY
        )
        self.timeout = timeout
        self.dry_run = dry_run
        # profile 未匹配本 provider 时不借用其 max_tokens（它属于别的模型）。
        self.max_tokens = profile.max_tokens if profile_matches else 0


class SenseNovaChatProvider(OpenAICompatibleChatProvider):
    """商汤 SenseNova 6.8 Flash — 使用 reasoning_effort 切换思考。"""

    def thinking_kwargs(self, enable_thinking: bool | None) -> dict[str, Any]:
        if enable_thinking is None:
            return {}
        return {
            "reasoning_effort": _MAX_REASONING_EFFORT if enable_thinking else "none"
        }


register_provider("sensenova", SenseNovaVisionProvider)
register_chat_provider("sensenova", SenseNovaChatProvider)
