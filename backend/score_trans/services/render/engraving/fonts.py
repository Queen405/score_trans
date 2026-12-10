from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from functools import lru_cache
import hashlib
from pathlib import Path
from threading import Lock
from typing import Literal

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont, TTLibError

from ....models.render.layout import DEFAULT_NOTE_WEIGHT, MIN_NOTE_WEIGHT, NoteFont

logger = logging.getLogger(__name__)


_FONT_DIR = Path(__file__).resolve().parents[3] / "assets" / "fonts"
FontFace = Literal["text", "sans", "arial", "arial-regular", "music"]
_WINDOWS_FONT_DIR = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
_MAC_ARIAL_DIRS = (
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
)

_FONT_FILES = {
    "sans": (
        _FONT_DIR / "Arimo-VF.ttf",
        "e43898b143ec826ac8cb4034816458a7047fbe0836558de2a1f8c6223ae3e0ca",
    ),
    "text": (
        _FONT_DIR / "NotoSerifSC-VF.ttf",
        "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9",
    ),
    "music": (
        _FONT_DIR / "Bravura.otf",
        "dca2d90c88437a701b1c2e71fa54e76f9fa41d7deee935d74dc871ea66ecfdd2",
    ),
}


@dataclass(frozen=True, slots=True)
class GlyphPath:
    path: str
    cursor_em: float
    units_per_em: int


class FontRegistry:
    def __init__(self) -> None:
        # Lazy glyph loading mutates the shared FontTools tables and reader.
        self._font_lock = Lock()
        self._fonts: dict[str, TTFont] = {}
        self._cmaps: dict[str, dict[int, str]] = {}
        self._glyph_sets: dict[tuple[str, int], object] = {}
        for role, (path, expected_hash) in _FONT_FILES.items():
            if not path.is_file():
                raise RuntimeError(f"缺少出版字体资产：{path}")
            actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise RuntimeError(f"出版字体校验失败：{path.name}")
            font = TTFont(path, lazy=True)
            self._fonts[role] = font
            self._cmaps[role] = font.getBestCmap() or {}

        for face, bold in (("arial", True), ("arial-regular", False)):
            arial = _load_system_arial(bold=bold)
            if arial is not None:
                self._fonts[face] = arial
                self._cmaps[face] = arial.getBestCmap() or {}

    def has_face(self, face: FontFace) -> bool:
        return face in self._fonts

    @property
    def manifest_hash(self) -> str:
        digest = hashlib.sha256()
        for role in sorted(_FONT_FILES):
            digest.update(_FONT_FILES[role][1].encode("ascii"))
        return digest.hexdigest()

    @lru_cache(maxsize=8192)
    def measure(
        self, text: str, font_size: float, weight: int = 400, *, font: FontFace = "text"
    ) -> float:
        with self._font_lock:
            return (
                sum(self._advance_em(char, weight, font) for char in text) * font_size
            )

    @lru_cache(maxsize=8192)
    def ink_bounds(
        self, text: str, font_size: float, weight: int = 400, *, font: FontFace = "text"
    ) -> tuple[float, float, float, float]:
        """Return text ink bounds relative to its start baseline.

        FontTools reports glyph coordinates with positive Y upwards.  SVG
        scene coordinates use positive Y downwards, so the vertical bounds are
        inverted here once and shared by all layout callers.
        """

        with self._font_lock:
            cursor_em = 0.0
            left_em: float | None = None
            top_em: float | None = None
            right_em: float | None = None
            bottom_em: float | None = None
            for char in text:
                try:
                    role, glyph_name = self._glyph(char, font)
                    ttfont = self._fonts[role]
                    glyph_set = self._glyph_set(role, weight)
                    pen = BoundsPen(glyph_set)
                    glyph_set[glyph_name].draw(pen)
                    if pen.bounds is not None:
                        x_min, y_min, x_max, y_max = pen.bounds
                        units_per_em = int(ttfont["head"].unitsPerEm)
                        scale = 1.0 / units_per_em
                        glyph_left = cursor_em + x_min * scale
                        glyph_right = cursor_em + x_max * scale
                        glyph_top = -y_max * scale
                        glyph_bottom = -y_min * scale
                        left_em = (
                            glyph_left if left_em is None else min(left_em, glyph_left)
                        )
                        top_em = glyph_top if top_em is None else min(top_em, glyph_top)
                        right_em = (
                            glyph_right
                            if right_em is None
                            else max(right_em, glyph_right)
                        )
                        bottom_em = (
                            glyph_bottom
                            if bottom_em is None
                            else max(bottom_em, glyph_bottom)
                        )
                except AssertionError:
                    logger.warning(
                        f"FontTools failed to draw glyph {char!r} (U+{ord(char):04X}), "
                        f"using fallback bounds (0, 0, 0, 0)"
                    )
                cursor_em += self._advance_em(char, weight, font)
            if left_em is None:
                return (0.0, 0.0, 0.0, 0.0)
            return (
                left_em * font_size,
                top_em * font_size,
                right_em * font_size,
                bottom_em * font_size,
            )

    @lru_cache(maxsize=8192)
    def paths(
        self, text: str, weight: int = 400, *, font: FontFace = "text"
    ) -> tuple[tuple[GlyphPath, ...], float]:
        with self._font_lock:
            cursor = 0.0
            result: list[GlyphPath] = []
            for char in text:
                try:
                    role, glyph_name = self._glyph(char, font)
                    ttfont = self._fonts[role]
                    units_per_em = int(ttfont["head"].unitsPerEm)
                    glyph_set = self._glyph_set(role, weight)
                    advance = glyph_set[glyph_name].width
                    pen = SVGPathPen(glyph_set)
                    self._glyph_set(role, weight)[glyph_name].draw(pen)
                    path = pen.getCommands()
                    if path:
                        result.append(GlyphPath(path, cursor, units_per_em))
                    cursor += advance / units_per_em
                except AssertionError:
                    logger.warning(
                        f"FontTools failed to draw glyph {char!r} (U+{ord(char):04X}), "
                        f"skipping path generation"
                    )
                    continue
            return tuple(result), cursor

    def _glyph_set(self, role: str, weight: int):
        weight = max(200, min(900, weight))
        key = (role, weight)
        if key not in self._glyph_sets:
            font = self._fonts[role]
            self._glyph_sets[key] = font.getGlyphSet(
                location={"wght": weight} if role in ("text", "sans") else None
            )
        return self._glyph_sets[key]

    def _advance_em(self, char: str, weight: int, face: FontFace) -> float:
        try:
            role, glyph_name = self._glyph(char, face)
            font = self._fonts[role]
            advance = self._glyph_set(role, weight)[glyph_name].width
            return advance / int(font["head"].unitsPerEm)
        except AssertionError:
            # Return a reasonable default advance when fontTools fails
            logger.warning(
                f"FontTools failed to get advance for {char!r}, using default 0.5em"
            )
            return 0.5

    def _glyph(self, char: str, face: FontFace) -> tuple[str, str]:
        codepoint = ord(char)
        roles: tuple[str, ...] = ("text", "music")
        if face != "text":
            roles = (face, *roles)
        for role in roles:
            glyph_name = self._cmaps.get(role, {}).get(codepoint)
            if glyph_name:
                return role, glyph_name
        # A missing glyph has a visible, measured fallback.
        replacement = self._cmaps["text"].get(ord("□"))
        if replacement:
            return "text", replacement
        raise ValueError(f"出版字体不包含字符 U+{codepoint:04X}：{char!r}")


def _load_system_arial(*, bold: bool) -> TTFont | None:
    if sys.platform == "win32":
        candidates = (_WINDOWS_FONT_DIR / ("arialbd.ttf" if bold else "arial.ttf"),)
    elif sys.platform == "darwin":
        candidates = tuple(
            directory / ("Arial Bold.ttf" if bold else "Arial.ttf")
            for directory in _MAC_ARIAL_DIRS
        )
    else:
        return None
    expected = "Arial-BoldMT" if bold else "ArialMT"
    for path in candidates:
        try:
            if path.is_file():
                font = TTFont(path, lazy=True)
                if font["name"].getDebugName(6) == expected:
                    return font
                font.close()
        except (OSError, TTLibError):
            continue
    return None


@lru_cache(maxsize=1)
def font_registry() -> FontRegistry:
    return FontRegistry()


NOTE_FONT_WEIGHT = DEFAULT_NOTE_WEIGHT
ACCIDENTAL_FONT_WEIGHT = 750
DYNAMIC_FONT_WEIGHT = 520


def note_font_profile(
    choice: NoteFont, weight: int = DEFAULT_NOTE_WEIGHT
) -> tuple[FontFace, int, float]:
    """Face, weight and optical width for score digits."""
    if choice == "arial":
        # System Arial comes in two static faces. Arimo supplies intermediate weights.
        if weight in (MIN_NOTE_WEIGHT, DEFAULT_NOTE_WEIGHT):
            face = "arial-regular" if weight == MIN_NOTE_WEIGHT else "arial"
            if font_registry().has_face(face):
                return face, weight, 1.0
        return "sans", weight, 1.0
    if choice == "noto-serif":
        return "text", weight, 1.0
    return "sans", weight, 0.84


def publication_text_font(classes: str) -> FontFace:
    if {"note", "part-name", "part-name-line"}.intersection(classes.split()):
        return "sans"
    return "text"


_ROLE_WEIGHTS = {
    "note": NOTE_FONT_WEIGHT,
    "accidental": ACCIDENTAL_FONT_WEIGHT,
    "score-title": 700,
    "score-title-line": 700,
    "part-name": 500,
    "part-name-line": 500,
    "measure-no": 500,
    "repeat-count": 500,
    "page-number": 400,
    "lyric": 500,
    "annotation": 400,
    "measure-attribute": 500,
    "dynamic": DYNAMIC_FONT_WEIGHT,
}


def publication_text_weight(classes: str) -> int:
    """Return the built-in type weight for a publication scene class list."""
    return next(
        (weight for name in classes.split() if (weight := _ROLE_WEIGHTS.get(name))),
        400,
    )
