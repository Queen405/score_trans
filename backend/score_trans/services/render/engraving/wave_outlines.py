from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path


@dataclass(frozen=True, slots=True)
class WaveGlyph:
    outline: RecordingPen
    advance: float
    bounds: tuple[float, float, float, float]


@lru_cache(maxsize=1)
def wave_glyphs() -> tuple[WaveGlyph, WaveGlyph]:
    path = (
        Path(__file__).resolve().parents[3]
        / "assets"
        / "fonts"
        / "leland-wave-outlines.json"
    )
    data = json.loads(path.read_text(encoding="utf-8"))

    def read(key: str) -> WaveGlyph:
        glyph = data[key]
        outline = RecordingPen()
        parse_path(glyph["path"], outline)
        left, bottom, right, top = glyph["bounds"]
        return WaveGlyph(outline, glyph["advance"], (left, bottom, right, top))

    return read("wave"), read("arrow")


def trill_tail_path(left: float, right: float, center: float, height: float) -> str:
    wave, _ = wave_glyphs()
    glyph_left, glyph_bottom, glyph_right, glyph_top = wave.bounds
    glyph_width = glyph_right - glyph_left
    scale_y = height / (glyph_top - glyph_bottom)
    span = right - left
    overlap = glyph_width - wave.advance
    count = max(1, round((span / scale_y - overlap) / wave.advance))
    scale_x = span / (count * wave.advance + overlap)
    pen = SVGPathPen(None)
    for index in range(count):
        wave.outline.replay(
            TransformPen(
                pen,
                (
                    scale_x,
                    0,
                    0,
                    -scale_y,
                    left + (index * wave.advance - glyph_left) * scale_x,
                    center + (glyph_top + glyph_bottom) * scale_y / 2,
                ),
            )
        )
    return pen.getCommands()
