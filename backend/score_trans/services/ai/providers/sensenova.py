"""SenseNova (商汤) chat provider."""

from __future__ import annotations

from typing import Any

from ..core.registry import register_chat_provider
from ._chat import OpenAICompatibleChatProvider

_MAX_REASONING_EFFORT = "max"


class SenseNovaChatProvider(OpenAICompatibleChatProvider):
    """商汤 SenseNova 6.9 Flash — 使用 reasoning_effort 切换思考。"""

    def thinking_kwargs(self, enable_thinking: bool | None) -> dict[str, Any]:
        if enable_thinking is None:
            return {}
        return {
            "reasoning_effort": _MAX_REASONING_EFFORT if enable_thinking else "none"
        }


register_chat_provider("sensenova", SenseNovaChatProvider)
