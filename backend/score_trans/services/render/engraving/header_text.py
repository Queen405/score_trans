"""页眉文字的字体测量、截断与边界定位。"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

from .fonts import font_registry, publication_text_font, publication_text_weight
from .primitives import _text
from .scene import SceneNode


def _ink_width(text: str, size: float, cls: str) -> float:
    left, _, right, _ = font_registry().ink_bounds(
        text, size, publication_text_weight(cls), font=publication_text_font(cls)
    )
    return right - left


def _fitting_prefix(
    text: str, width: float, size: float, cls: str, suffix: str = ""
) -> int:
    low, high = 0, len(text) + 1
    while high - low > 1:
        middle = (low + high) // 2
        if _ink_width(text[:middle].rstrip() + suffix, size, cls) <= width:
            low = middle
        else:
            high = middle
    while 0 < low < len(text) and unicodedata.combining(text[low]):
        low -= 1
    return low


@dataclass(frozen=True, slots=True)
class _BoundedTextStyle:
    cls: str
    size: float
    left: float
    right: float
    anchor: Literal["start", "middle", "end"] = "start"
    attrs: dict[str, str | float | int] | None = None
    weight: int | None = None


def _bounded_text(
    x: float, baseline: float, value: str, options: _BoundedTextStyle
) -> SceneNode:
    registry = font_registry()
    weight = (
        options.weight
        if options.weight is not None
        else publication_text_weight(options.cls)
    )
    font = publication_text_font(options.cls)
    ink_left, _, ink_right, _ = registry.ink_bounds(
        value, options.size, weight, font=font
    )
    advance = registry.measure(value, options.size, weight, font=font)
    offset = (
        advance / 2
        if options.anchor == "middle"
        else advance
        if options.anchor == "end"
        else 0.0
    )
    x = max(
        options.left - ink_left + offset,
        min(x, options.right - ink_right + offset),
    )
    return _text(
        options.cls,
        x,
        baseline,
        value,
        options.size,
        anchor=options.anchor,
        attrs=options.attrs,
        weight=weight,
    )
