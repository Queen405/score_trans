from __future__ import annotations

from .protocols import OCRProvider
from .text import infer_text_role, normalize_text_role
from .utils import (
    _font_size_from_raw,
    _ocr_blocks_are_useful,
    is_deepseek_ocr_model,
    persisted_ocr_settings,
)

__all__ = [
    "OCRProvider",
    "infer_text_role",
    "normalize_text_role",
    "is_deepseek_ocr_model",
    "_ocr_blocks_are_useful",
    "_font_size_from_raw",
    "persisted_ocr_settings",
]
