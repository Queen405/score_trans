"""Alibaba DashScope (百炼) vision provider for AI transcription."""

from __future__ import annotations

from ..core.registry import register_provider
from .openai_compatible import OpenAICompatibleVisionProvider

_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
_DEFAULT_MODEL = "qwen-vl-max"


class DashScopeVisionProvider(OpenAICompatibleVisionProvider):
    """阿里云百炼 DashScope，支持 qwen-vl-max / qwen3-vl-plus 等视觉模型。"""

    provider_name = "dashscope"
    default_url = _BASE_URL
    default_model = _DEFAULT_MODEL


register_provider("dashscope", DashScopeVisionProvider)
register_provider("aliyun", DashScopeVisionProvider)
