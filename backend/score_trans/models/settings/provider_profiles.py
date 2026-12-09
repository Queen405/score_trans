from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

LlmProviderKind = Literal["ocr", "ai", "assistant"]

DEEPSEEK_OFFICIAL_PROVIDER = "deepseek_official"
DEEPSEEK_OFFICIAL_IDS: dict[LlmProviderKind, str] = {
    "ocr": "deepseek_official_ocr",
    "ai": "deepseek_official_vision",
    "assistant": "deepseek_official_assistant",
}
DEEPSEEK_API_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_FLASH_MODEL = "deepseek-flash"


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
