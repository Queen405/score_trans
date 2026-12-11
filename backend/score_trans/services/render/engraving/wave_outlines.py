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
