"""文字与数字字形的墨迹边界及基线换算。"""

from __future__ import annotations

from functools import lru_cache

from .fonts import FontFace, font_registry
from .geometry_types import InkBox
from .style import PublicationStyle


def _empty_box() -> InkBox:
    return InkBox(0.0, 0.0, 0.0, 0.0)


@lru_cache(maxsize=4096)
def _centered_text_box(
    value: str, size: float, weight: int = 400, *, font: FontFace = "text"
) -> InkBox:
    """Centred text ink box.

    Memoised: a real 561-measure score calls this 72k times with only 14
    distinct arguments. The cache is cleared alongside the font registry, since
    the result depends entirely on it.
    """
    registry = font_registry()
    left, top, right, bottom = registry.ink_bounds(value, size, weight, font=font)
    advance = registry.measure(value, size, weight, font=font)
    return InkBox(left - advance / 2, top, right - advance / 2, bottom)


def _note_box(value: str, style: PublicationStyle) -> InkBox:
    box = _centered_text_box(
        value, style.note_size, style.note_font_weight, font=style.note_font_face
    )
    width_scale = style.note_width_scale
    return InkBox(box.left * width_scale, box.top, box.right * width_scale, box.bottom)


@lru_cache(maxsize=4096)
def _left_aligned_text_box(value: str, size: float, weight: int = 500) -> InkBox:
    """Text ink box starting at the origin and extending rightward by advance.

    Used for left-aligned lyrics whose left edge sits at the note centre
    rather than being centred on it.
    """
    registry = font_registry()
    left, top, _right, bottom = registry.ink_bounds(value, size, weight)
    advance = registry.measure(value, size, weight)
    return InkBox(left, top, advance, bottom)


_EAST_ASIAN_RANGES = (
    (0x2E80, 0x9FFF),
    (0xF900, 0xFAFF),
    (0x20000, 0x2FA1F),
)


_LYRIC_PREFIX_PUNCTUATION = "([{（《〈「『【“‘"


_LYRIC_SUFFIX_PUNCTUATION = ",.!?;:!?！？；：，。、)]}）》〉」』】”’…—~"


def lyric_text_box(text: str, size: float, *, melisma: bool = False) -> InkBox:
    """Return a lyric's full ink box relative to its musical note anchor."""
    if melisma:
        return _left_aligned_text_box(text, size)
    registry = font_registry()
    if any(
        any(start <= ord(char) <= end for start, end in _EAST_ASIAN_RANGES)
        for char in text
    ):
        prefix = 0
        while prefix < len(text) and text[prefix] in _LYRIC_PREFIX_PUNCTUATION:
            prefix += 1
        suffix = len(text)
        while suffix > prefix and text[suffix - 1] in _LYRIC_SUFFIX_PUNCTUATION:
            suffix -= 1
        prefix_width = registry.measure(text[:prefix], size, 500)
        core_width = registry.measure(text[prefix:suffix], size, 500)
        left = -prefix_width - core_width / 2
        _ink_left, top, _ink_right, bottom = registry.ink_bounds(text, size, 500)
        advance = registry.measure(text, size, 500)
        return InkBox(left, top, left + advance, bottom)
    return _centered_text_box(text, size, 500)


def _translated(box: InkBox, x: float, y: float) -> InkBox:
    return InkBox(box.left + x, box.top + y, box.right + x, box.bottom + y)
