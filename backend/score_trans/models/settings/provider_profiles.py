from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

LlmProviderKind = Literal["ocr", "ai", "assistant"]


@dataclass(frozen=True, slots=True)
class LlmProviderProfile:
    id: str
    label: str
    provider: str
    base_url: str
    model: str
    description: str = ""
    fallback_model: str = ""
    # 输出 token 上限；0 表示未配置（回退到环境变量，再回退兼容默认值）。
    max_tokens: int = 0
    # 模型总上下文窗口；0 表示使用聊天服务的保守默认值。
    context_tokens: int = 0
