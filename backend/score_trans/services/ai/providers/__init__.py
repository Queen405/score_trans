from __future__ import annotations

# Import sub-modules to auto-register providers in the global registry.
from . import agnes, dashscope, deepseek, mock, openai_compatible, sensenova
from . import _chat  # noqa: F401 — registers the OpenAI-compatible chat provider

__all__ = [
    "agnes",
    "dashscope",
    "deepseek",
    "mock",
    "openai_compatible",
    "sensenova",
]
