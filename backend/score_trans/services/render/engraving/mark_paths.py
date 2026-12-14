"""生成滑音、弦乐扫弦、琶音和古筝技法的路径。"""

from __future__ import annotations

from functools import lru_cache

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

from ....models.common.types import InstrumentProfile
from .mark_primitives import _BASE_SIZE, _circle, _path
from .scene import SceneNode
from .style import PublicationStyle
from .wave_outlines import WaveGlyph, wave_glyphs


@lru_cache(maxsize=512)
def _arpeggio_outline(em: float, height: float | None, *, renderer: str) -> str:
    wave, end_arrow = wave_glyphs()
    height = em if height is None else height
    arrow = renderer != "arpeggio"
    wave_count = max(1, round(height / (em * 0.3)) - int(arrow))
    wave_left, wave_bottom, wave_right, wave_top = wave.bounds
    if arrow:
        _, bottom, arrow_right, top = end_arrow.bounds
        length = wave_count * wave.advance + arrow_right
    else:
        bottom, top = wave_bottom, wave_top
        length = (wave_count - 1) * wave.advance + wave_right - wave_left

    # Font advances preserve the deliberate overlap between adjacent glyphs.
    signed_scale = height / length
    if renderer != "reverse-arpeggio":
        signed_scale = -signed_scale
    center = (bottom + top) / 2
    pen = SVGPathPen(None)

    def place(glyph: WaveGlyph, pos: float) -> None:
        glyph.outline.replay(
            TransformPen(
                pen,
                (
                    0,
                    signed_scale,
                    signed_scale,
                    0,
                    -center * signed_scale,
                    (pos - length / 2) * signed_scale,
                ),
            )
        )

    for index in range(wave_count):
        place(wave, index * wave.advance - wave_left)
    if arrow:
        place(end_arrow, wave_count * wave.advance)
    return pen.getCommands()


STRAIGHT_SLIDES = frozenset({"scoop", "plop", "doit", "falloff"})
RETURN_SLIDES = frozenset({"lower-return-slide", "upper-return-slide"})
FLOWER = "guzheng-board-front-flower"


def slide_marks(
    renderer: str, role: str, width: float, zheng: bool
) -> list[SceneNode] | None:
    if zheng and renderer in {"scoop", "plop"}:
        sign = -1 if renderer == "scoop" else 1
        return [
            _path(
                f"M -6 {-6 * sign} Q 3 {-3 * sign} 6 {6 * sign} M 1 {3 * sign} L 6 {6 * sign} L 8 {sign}",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer in STRAIGHT_SLIDES:
        sign = -1 if renderer in {"scoop", "doit"} else 1
        return [
            _path(
                f"M -9.6 {-9.6 * sign} L 9.6 {9.6 * sign} M 1.87 {7.53 * sign} L 9.6 {9.6 * sign} L 7.53 {1.87 * sign}",
                role=role,
                stroke_width=1.6,
            )
        ]
    if renderer == "finger-pad-slide":
        return [
            _path("M -7 -9 Q 2 -5 6 9 M 0 5 L 6 9 L 8 2", role=role, stroke_width=1.5),
            _circle(0.75, -2.5, 2.25, role=role, fill="#171717", width=0),
        ]
    if renderer in RETURN_SLIDES:
        sign = 1 if renderer == "lower-return-slide" else -1
        return [
            _path(
                f"M -9 {-5 * sign} Q -8 {6 * sign} 0 {6 * sign} Q 8 {6 * sign} 9 {-5 * sign} "
                f"M 5 {sign} L 9 {-5 * sign} L 12 {1.5 * sign}",
                role=role,
                stroke_width=width,
            )
        ]
    return None


def guzheng_marks(
    renderer: str, role: str, width: float, sweep_step: int
) -> list[SceneNode] | None:
    if renderer == "guzheng-sweep-tremolo":
        return [
            _path(
                "M -15 0 Q -12 -5 -9 0 M -15 -2 Q -12 -9 -9 -2 "
                "M -5 -4 V 1 H 0 V -4 M 4 -4 V 1 H 9 V -4 "
                "M 13 -4 V 1 H 18 V -4",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "guzheng-double-tuo":
        return [
            _path(
                "M -10 -5 V 5 H 10 V -5 M -5 -4 V 0 H 5 V -4",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "guzheng-double-mo":
        return [
            _path(
                "M -7 -6 L -2 4 M 2 -6 L 7 4",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "guzheng-board-front-flower":
        return [
            _path(
                "M 0 -12 V 0 M -6 -9 L 6 -3 M 6 -9 L -6 -3 "
                "M -6 -6 H 6 M -7 3 H 7 M -5 7 H 4 V 11 Q 4 14, 8 11",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "guzheng-on-beat-flower":
        return [
            _path(
                "M 0 -9 V 9 M -9 0 H 9 M -6.5 -6.5 L 6.5 6.5 M 6.5 -6.5 L -6.5 6.5",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer in {"guzheng-ascending-scrape", "guzheng-descending-scrape"}:
        direction = -1 if renderer == "guzheng-ascending-scrape" else 1
        end_y = direction * 9
        start_y = -direction * 9
        return [
            _path(
                f"M -10 {start_y} L 10 {end_y} "
                f"M 4 {end_y} L 10 {end_y} L 9 {end_y - direction * 6}",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "guzheng-vibrato":
        return [
            _path(
                "M -11 0 q 3 -4 6 0 q 3 4 6 0 q 3 -4 6 0 q 3 4 6 0",
                role=role,
                stroke_width=width,
            )
        ]
    return None


def string_sweep(
    role: str,
    width: float,
    instrument_profile: InstrumentProfile,
    content_height: float | None,
) -> list[SceneNode]:
    if instrument_profile == "ruan":
        # 阮的扫弦用两支带双横线的短箭头。
        path = (
            "M -11 -6 L -5 4 M -8 3 L -5 4 L -6 1 "
            "M -11 -2 L -7 -3 M -9 1 L -5 0 "
            "M 0 -6 L 6 4 M 3 3 L 6 4 L 5 1 "
            "M 0 -2 L 4 -3 M 2 1 L 6 0"
        )
    else:
        # 古筝的扫弦覆盖整个和弦，顶部有三条短横线。
        height = max(24.0, content_height or 24.0)
        top = -height / 2
        bottom = height / 2
        crossbar_step = min(6.0, height / 5)
        path = (
            f"M 0 {top:g} V {bottom:g} "
            f"M -4 {bottom - 4:g} L 0 {bottom:g} L 4 {bottom - 4:g} "
            f"M -6 {top:g} H 0 "
            f"M -6 {top + crossbar_step:g} H 0 "
            f"M -6 {top + crossbar_step * 2:g} H 0"
        )
    return [_path(path, role=role, stroke_width=width)]


def arpeggio(
    renderer: str, role: str, style: PublicationStyle, content_height: float | None
) -> list[SceneNode]:
    return [
        _path(
            _arpeggio_outline(
                style.note_size
                * style.chord_scale_y
                * _BASE_SIZE
                / style.annotation_size,
                content_height,
                renderer=renderer,
            ),
            fill="#171717",
            stroke="none",
            stroke_width=0.0,
            role=role,
        )
    ]


def three_slashes(size: float, role: str) -> SceneNode:
    """以左端和中间斜线的中心高度为原点，三笔从左下向右上平行排列。"""
    width, half_rise, step = size * 0.34, size * 0.09, size * 0.12
    path = " ".join(
        f"M 0 {y + half_rise:g} L {width:g} {y - half_rise:g}"
        for y in (-step, 0.0, step)
    )
    return _path(path, role=role, stroke_width=max(1.0, size * 0.06))
