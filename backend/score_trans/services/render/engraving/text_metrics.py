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


@lru_cache(maxsize=4096)
def _left_aligned_text_box(value: str, size: float, weight: int = 500) -> InkBox:
    """Ink box whose pen starts at the note anchor and extends rightward."""
    registry = font_registry()
    left, top, _right, bottom = registry.ink_bounds(value, size, weight)
    advance = registry.measure(value, size, weight)
    return InkBox(left, top, advance, bottom)


def lyric_display_text(text: str) -> str:
    """Return the visible lyric text; syllable links are drawn separately."""
    return text.removesuffix("-") if len(text) > 1 else text


def _note_box(value: str, style: PublicationStyle) -> InkBox:
    box = _centered_text_box(
        value, style.note_size, style.note_font_weight, font=style.note_font_face
    )
    width_scale = style.note_width_scale
    return InkBox(box.left * width_scale, box.top, box.right * width_scale, box.bottom)


_EAST_ASIAN_RANGES = (
    (0x2E80, 0x9FFF),
    (0xF900, 0xFAFF),
    (0x20000, 0x2FA1F),
)

_LYRIC_PREFIX_PUNCTUATION = "([{（《〈「『【“‘"


_LYRIC_SUFFIX_PUNCTUATION = ",.!?;:!?！？；：，。、)]}）》〉」』】”’…—~"


def has_cjk(text: str) -> bool:
    return any(
        any(start <= ord(char) <= end for start, end in _EAST_ASIAN_RANGES)
        for char in text
    )


def lyric_pen_offset(text: str, size: float) -> float:
    """Pen-origin x offset from the note anchor for a lyric token.

    CJK lyrics align their core text box centre on the note so prefix brackets
    hang to the left without displacing the character off the note. Latin tokens
    keep advance-width centring.
    """
    registry = font_registry()
    if not has_cjk(text):
        return -registry.measure(text, size, 500) / 2
    prefix = 0
    while prefix < len(text) and text[prefix] in _LYRIC_PREFIX_PUNCTUATION:
        prefix += 1
    suffix = len(text)
    while suffix > prefix and text[suffix - 1] in _LYRIC_SUFFIX_PUNCTUATION:
        suffix -= 1
    if suffix <= prefix:
        return -registry.measure(text, size, 500) / 2
    core = text[prefix:suffix]
    prefix_advance = registry.measure(text[:prefix], size, 500)
    core_advance = registry.measure(core, size, 500)
    return -(prefix_advance + core_advance / 2)


def lyric_text_box(text: str, size: float, *, melisma: bool = False) -> InkBox:
    """Actual drawn ink box of a lyric relative to its note anchor x."""
    text = lyric_display_text(text)
    if melisma:
        return _left_aligned_text_box(text, size)
    registry = font_registry()
    pen_offset = lyric_pen_offset(text, size)
    ink_left, ink_top, ink_right, ink_bottom = registry.ink_bounds(text, size, 500)
    return InkBox(
        pen_offset + ink_left,
        ink_top,
        pen_offset + ink_right,
        ink_bottom,
    )


def _translated(box: InkBox, x: float, y: float) -> InkBox:
    return InkBox(box.left + x, box.top + y, box.right + x, box.bottom + y)
