"""Agnes 3.0 Flash vision and chat providers."""

from __future__ import annotations

from typing import Any

from ..core.registry import register_chat_provider, register_provider
from ._chat import OpenAICompatibleChatProvider
from .openai_compatible import OpenAICompatibleVisionProvider


class AgnesVisionProvider(OpenAICompatibleVisionProvider):
    """Enable the highest documented thinking mode for Agnes vision requests."""

    provider_name = "agnes"
    extra_body: dict[str, Any] = {"chat_template_kwargs": {"enable_thinking": True}}


class AgnesChatProvider(OpenAICompatibleChatProvider):
    """Agnes 3.0 Flash — thinking mode uses nested ``chat_template_kwargs``."""

    def thinking_kwargs(self, enable_thinking: bool | None) -> dict[str, Any]:
        if enable_thinking is None:
            return {}
        return {"chat_template_kwargs": {"enable_thinking": enable_thinking}}


register_provider("agnes", AgnesVisionProvider)
register_chat_provider("agnes", AgnesChatProvider)
