"""读取以出版坐标为基准的旧版设置。历史库只在用户保存版式时写入新标识。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from math import floor

from ..models.render.layout import (
    BASE_CONTENT_SCALE_PERCENT,
    DEFAULT_HEADER_GAP_MM,
    MAX_HEADER_GAP_MM,
    MAX_VERTICAL_GAP_PX,
    VERTICAL_GAP_PX_FIELDS,
    round_gap_pixels,
)

SCALE_FIELD = "jianpu_content_scale_percent"
SCALE_VERSION = "_score_scale_version"


def _normalized_scale(original: int) -> int:
    return floor(original * 100 / BASE_CONTENT_SCALE_PERCENT + 0.5)


def _base_distance(value: float, percent: int, maximum: float) -> float:
    return min(maximum, round_gap_pixels(value * 100 / percent))


def upgraded_scale_fields(
    values: Mapping[str, str | int | float | None],
) -> dict[str, float | int]:
    """只转换曾经按纸面绝对距离保存的间距，字号倍率、边距、页脚保护不变。"""
    original = int(values.get(SCALE_FIELD) or BASE_CONTENT_SCALE_PERCENT)
    percent = _normalized_scale(original)
    result: dict[str, float | int] = {SCALE_FIELD: percent}
    if percent == 100:
        return result
    for name in (*VERTICAL_GAP_PX_FIELDS, "header_gap_mm"):
        field = f"jianpu_{name}"
        value = values.get(
            field, DEFAULT_HEADER_GAP_MM if name == "header_gap_mm" else None
        )
        if value is not None and value != "":
            limit = (
                MAX_HEADER_GAP_MM if name == "header_gap_mm" else MAX_VERTICAL_GAP_PX
            )
            result[field] = _base_distance(float(value), percent, limit)
    return result


def _upgrade_key_fields(fields: list[str]) -> bool:
    original = int(fields[0])
    if original == BASE_CONTENT_SCALE_PERCENT or not 65 <= original <= 100:
        return False
    percent = _normalized_scale(original)
    fields[0] = f"s{percent}"
    fields[10] = str(
        _base_distance(float(fields[10]), percent, MAX_HEADER_GAP_MM)
    ).removesuffix(".0")
    # 行距、分谱、声线、歌词行距、词音距离。歌词的注释层倍率保留原值。
    for index in (1, 16, 17, 18, 19):
        token, sep, ratio = fields[index].partition("~")
        if token.startswith("px"):
            px = _base_distance(int(token[2:]) / 100, percent, MAX_VERTICAL_GAP_PX)
            fields[index] = f"px{round(px * 100)}{sep}{ratio}"
    return True


def restored_layout_key(key: str) -> str:
    """同步换算已保存的桌面排版键，单纯打开旧谱不应触发自动重排。"""
    if not key.startswith('["'):
        return key
    try:
        data = json.loads(key)
        if not isinstance(data, list) or not data or not isinstance(data[0], str):
            return key
        fields = data[0].split(":")
        if len(fields) < 20 or not fields[0].isdigit():
            return key
        if not _upgrade_key_fields(fields):
            return key
        data[0] = ":".join(fields)
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    except (ValueError, OverflowError):
        return key
