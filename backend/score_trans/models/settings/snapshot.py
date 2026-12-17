"""同一次读取的所有设置。解析字段时只访问快照，避免相邻字段来自不同次提交。"""

from __future__ import annotations

import math

from ..common.types import ReviewEffort

from .config import (
    DEFAULT_OMR_MAX_PARALLEL_PAGES,
    MAX_OMR_PARALLEL_PAGES,
    MIN_OMR_PARALLEL_PAGES,
)


class SettingsSnapshot(dict[str, str]):
    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.get(key, "")
        if not value:
            return default
        return value.strip().lower() not in {"0", "false", "no", "off", ""}

    def get_float(self, key: str, default: float = 0.0) -> float:
        value = self.get(key, "")
        if not value:
            return default
        try:
            parsed = float(value)
        except ValueError:
            return default
        return parsed if math.isfinite(parsed) else default

    def get_int(self, key: str, default: int = 0) -> int:
        value = self.get(key, "")
        if not value:
            return default
        try:
            return max(0, int(value))
        except ValueError:
            return default

    def review_effort(self) -> ReviewEffort:
        value = self.get("ai_review_effort")
        if value == "low":
            return "low"
        return "max" if value == "max" else "high"

    def review_limit(self) -> int:
        return max(1, min(4, self.get_int("ai_review_concurrency", 1)))

    def omr_max_parallel_pages(self) -> int:
        value = self.get_int("omr_max_parallel_pages", DEFAULT_OMR_MAX_PARALLEL_PAGES)
        if MIN_OMR_PARALLEL_PAGES <= value <= MAX_OMR_PARALLEL_PAGES:
            return value
        return DEFAULT_OMR_MAX_PARALLEL_PAGES
