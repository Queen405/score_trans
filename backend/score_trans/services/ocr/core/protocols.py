from __future__ import annotations

from pathlib import Path
from typing import Protocol

from score_trans.models.score import OCRTextBlock


class OCRProvider(Protocol):
    def recognize(self, image_path: str | Path) -> list[OCRTextBlock]:
        """Return OCR text blocks for an image file."""
