"""SenseNova (商汤) vision and chat providers."""

from __future__ import annotations

from typing import Any

from ..core.registry import register_chat_provider, register_provider
from ._chat import OpenAICompatibleChatProvider
from .openai_compatible import OpenAICompatibleVisionProvider

_VISION_BASE_URL = "https://token.sensenova.cn/v1"
_VISION_DEFAULT_MODEL = "sensenova-6.8-flash"
_VISION_TIMEOUT = 180.0
_MAX_REASONING_EFFORT = "max"


class SenseNovaVisionProvider(OpenAICompatibleVisionProvider):
    """商汤 SenseNova 6.8 Flash — 视觉转写使用最高思考档位。"""

    extra_body: dict[str, Any] = {"reasoning_effort": _MAX_REASONING_EFFORT}

    provider_name = "sensenova"
    default_url = _VISION_BASE_URL
    default_model = _VISION_DEFAULT_MODEL
    default_timeout = _VISION_TIMEOUT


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
