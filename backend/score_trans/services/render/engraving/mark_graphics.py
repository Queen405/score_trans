from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path

from ....domain.performance_marks import get_performance_mark
from ....models.common.errors import RenderError
from ....models.common.types import InstrumentProfile
from .fonts import font_registry
from .scene import BBox, SceneNode
from .style import NOTATION_DOT_SCALE, PublicationStyle
from .wave_outlines import WaveGlyph, wave_glyphs


_BASE_SIZE = 15.0
ARPEGGIO_RENDERERS = frozenset({"arpeggio", "ascending-arpeggio", "reverse-arpeggio"})
# SMuFL glyphs come from the pinned Bravura asset. They are converted to
# deterministic SVG paths by the normal publication text pipeline, so preview
# and export never depend on fonts installed on the user's machine.
_MUSIC_GLYPHS = {
    "down-bow": ("\ue610", 36.0),
    "up-bow": ("\ue612", 36.0),
    "breath-mark": ("\ue4ce", 34.0),
    "accent": ("\ue4a0", 36.0),
    "marcato": ("\ue4ac", 36.0),
    "tenuto": ("\ue4a4", 36.0),
    "staccatissimo": ("\ue4a6", 34.0),
    "fermata": ("\ue4c0", 38.0),
    "trill": ("\ue566", 28.0),
    "turn": ("\ue567", 38.0),
    # GB/T 46845-2025 7.5.5 uses the slashed turn for the inverted turn.
    "inverted-turn": ("\ue569", 38.0),
    "upper-trill": ("\ue56c", 38.0),
    "lower-trill": ("\ue56d", 38.0),
}
_TEXT_FONT_SIZES = {
    "throw-bow": 19.0,
    "fingering": 18.0,
    "pluck": 19.0,
    "hook-string": 18.0,
    "open-string": 16.0,
    "inner-string": 16.0,
    "outer-string": 16.0,
}
_TEXT_RENDERERS = frozenset(
    {
        *_MUSIC_GLYPHS,
        "fingering",
        "throw-bow",
        "pluck",
        "hook-string",
        "open-string",
        "inner-string",
        "outer-string",
        "fallback-text",
    }
)


@dataclass(frozen=True, slots=True)
class _GraphicSpec:
    renderer: str
    box: BBox


def _text_label(mark_id: str, renderer: str) -> str:
    if renderer == "fallback-text":
        return mark_id
    if renderer in _MUSIC_GLYPHS:
        return _MUSIC_GLYPHS[renderer][0]
    if renderer == "fingering":
        return {"1": "一", "2": "二", "3": "三", "4": "四"}[mark_id.rsplit("-", 1)[-1]]
    if renderer == "throw-bow":
        return "九"
    if renderer == "pluck":
        return "+"
    if renderer == "hook-string":
        return "勹"
    return {
        "open-string": "0",
        "inner-string": "内",
        "outer-string": "外",
    }.get(renderer, mark_id)


def _renderer_font_size(renderer: str) -> float:
    if renderer in _MUSIC_GLYPHS:
        return _MUSIC_GLYPHS[renderer][1] * 1.08
    return _TEXT_FONT_SIZES.get(renderer, _BASE_SIZE)


def _spec(mark_id: str) -> _GraphicSpec:
    mark = get_performance_mark(mark_id)
    if mark is None:
        label = _text_label(mark_id, "fallback-text")
        left, top, right, bottom = font_registry().ink_bounds(label, _BASE_SIZE)
        return _GraphicSpec(
            "fallback-text",
            BBox(
                left - font_registry().measure(label, _BASE_SIZE) / 2,
                top,
                right - left,
                bottom - top,
            ),
        )
    if mark.renderer == "directional-slide":
        raise RenderError(f"连续滑音不能作为普通演奏标记绘制：{mark_id}")
    renderer = mark.renderer
    if renderer in _TEXT_RENDERERS:
        label = _text_label(mark_id, renderer)
        font_size = _renderer_font_size(renderer)
        left, top, right, bottom = font_registry().ink_bounds(label, font_size)
        advance = font_registry().measure(label, font_size)
        return _GraphicSpec(
            renderer,
            BBox(left - advance / 2, top, right - left, bottom - top),
        )
    if renderer == "staccato":
        radius = 3.2 * NOTATION_DOT_SCALE
        return _GraphicSpec(renderer, BBox(-radius, -radius, radius * 2, radius * 2))
    return _GraphicSpec(renderer, BBox(0, 0, mark.visual_width, mark.visual_height))


def mark_graphic_box(
    mark_id: str,
    style: PublicationStyle,
    *,
    content_height: float | None = None,
) -> BBox:
    """Return the mark ink box in the event coordinate system."""

    spec = _spec(mark_id)
    factor = style.annotation_size / _BASE_SIZE
    if spec.renderer in _TEXT_RENDERERS:
        return BBox(
            spec.box.x * factor,
            spec.box.y * factor,
            spec.box.width * factor,
            spec.box.height * factor,
        )
    mark = get_performance_mark(mark_id)
    assert mark is not None
    local_content_height = content_height / factor if content_height else None
    primitives = _primitive_nodes(
        spec.renderer,
        mark_id,
        "technical",
        style,
        content_height=local_content_height,
    )
    actual = _primitive_bounds(primitives)
    if spec.renderer == "staccato" or spec.renderer in ARPEGGIO_RENDERERS:
        return BBox(
            actual.x * factor,
            actual.y * factor,
            actual.width * factor,
            actual.height * factor,
        )
    width = max(actual.width, mark.visual_width)
    height = max(actual.height, mark.visual_height)
    centered = BBox(
        actual.x + (actual.width - width) / 2,
        actual.y + (actual.height - height) / 2,
        width,
        height,
    )
    return BBox(
        centered.x * factor,
        centered.y * factor,
        centered.width * factor,
        centered.height * factor,
    )


def build_mark_graphic(
    mark_id: str,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    role: str,
    source_attrs: dict[str, str | float | int],
    content_height: float | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> SceneNode:
    """Build one deterministic, semantically-addressable performance mark."""

    spec = _spec(mark_id)
    factor = style.annotation_size / _BASE_SIZE
    local_box = mark_graphic_box(mark_id, style, content_height=content_height)
    bbox = BBox(x + local_box.x, y + local_box.y, local_box.width, local_box.height)
    classes = f"performance-mark {role}"
    if spec.renderer == "staccato":
        classes += " staccato"
    attrs: dict[str, str | float | int] = {
        "class": classes,
        "data-mark": mark_id,
        "aria-label": mark_id,
        "data-bbox": bbox.as_data(),
        "transform": f"translate({x:g} {y:g}) scale({factor:g})",
        **source_attrs,
    }
    group = SceneNode("g", attrs)
    group.children.extend(
        _primitive_nodes(
            spec.renderer,
            mark_id,
            role,
            style,
            content_height=content_height / factor if content_height else None,
            instrument_profile=instrument_profile,
        )
    )
    return group


def _path(
    d: str,
    *,
    fill: str = "none",
    stroke: str = "#171717",
    stroke_width: float = 1.7,
    role: str,
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if fill == "none":
        classes += " performance-mark-stroke technique-mark"
    else:
        classes += " performance-mark-fill"
    return SceneNode(
        "path",
        {
            "class": classes,
            "d": d,
            "stroke": stroke,
            "stroke-width": stroke_width,
            "fill": fill,
        },
    )


def _line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    role: str,
    width: float = 1.7,
) -> SceneNode:
    return SceneNode(
        "line",
        {
            "class": f"performance-mark-primitive {role} performance-mark-stroke technique-mark",
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
            "stroke": "#171717",
            "stroke-width": width,
            "fill": "none",
        },
    )


def _circle(
    cx: float,
    cy: float,
    radius: float,
    *,
    role: str,
    fill: str = "none",
    width: float = 1.7,
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if fill == "none":
        classes += " performance-mark-stroke technique-mark"
    else:
        classes += " performance-mark-fill"
    return SceneNode(
        "circle",
        {
            "class": classes,
            "cx": cx,
            "cy": cy,
            "r": radius,
            "stroke": "#171717",
            "stroke-width": width,
            "fill": fill,
        },
    )


def _text(
    value: str, *, role: str, font_size: float = _BASE_SIZE, music: bool = False
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if music:
        classes += " music-symbol"
    return SceneNode(
        "text",
        {
            "class": classes,
            "x": 0,
            "y": 0,
            "font-size": font_size,
            "text-anchor": "middle",
        },
        value,
    )


def _primitive_bounds(nodes: list[SceneNode]) -> BBox:
    bounds: BBox | None = None
    for node in nodes:
        tag = node.tag
        stroke = float(node.attrs.get("stroke-width", 0)) / 2
        if tag == "path":
            pen = BoundsPen(None)
            parse_path(str(node.attrs["d"]), pen)
            if pen.bounds is None:
                continue
            left, top, right, bottom = pen.bounds
            current = BBox(
                left - stroke,
                top - stroke,
                right - left + stroke * 2,
                bottom - top + stroke * 2,
            )
        elif tag == "line":
            x1 = float(node.attrs["x1"])
            y1 = float(node.attrs["y1"])
            x2 = float(node.attrs["x2"])
            y2 = float(node.attrs["y2"])
            current = BBox(
                min(x1, x2) - stroke,
                min(y1, y2) - stroke,
                abs(x2 - x1) + stroke * 2,
                abs(y2 - y1) + stroke * 2,
            )
        elif tag == "circle":
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            radius = float(node.attrs["r"]) + stroke
            current = BBox(cx - radius, cy - radius, radius * 2, radius * 2)
        elif tag == "ellipse":
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            rx = float(node.attrs["rx"]) + stroke
            ry = float(node.attrs["ry"]) + stroke
            current = BBox(cx - rx, cy - ry, rx * 2, ry * 2)
        else:
            continue
        bounds = current if bounds is None else _union(bounds, current)
    if bounds is None:
        raise RenderError("演奏标记没有可见图元")
    return bounds


def _union(left: BBox, right: BBox) -> BBox:
    x = min(left.x, right.x)
    y = min(left.y, right.y)
    right_edge = max(left.x + left.width, right.x + right.width)
    bottom_edge = max(left.y + left.height, right.y + right.height)
    return BBox(x, y, right_edge - x, bottom_edge - y)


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


def _primitive_nodes(
    renderer: str,
    mark_id: str,
    role: str,
    style: PublicationStyle,
    *,
    content_height: float | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> list[SceneNode]:
    width = style.stroke_width
    if renderer in _TEXT_RENDERERS:
        font_size = _renderer_font_size(renderer)
        return [
            _text(
                _text_label(mark_id, renderer),
                role=role,
                font_size=font_size,
                music=renderer in _MUSIC_GLYPHS,
            )
        ]
    if renderer == "staccato":
        radius = 3.2 * NOTATION_DOT_SCALE
        return [
            _path(
                f"M {-radius:g} {-radius:g} L {radius:g} {-radius:g} L 0 {radius:g} Z",
                fill="#171717",
                stroke="none",
                stroke_width=0,
                role=role,
            )
        ]
    if renderer == "three-slash":
        return [
            _path(
                "M 0 8 L 4 0 M 4 8 L 8 0 M 8 8 L 12 0",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "natural-harmonic":
        return [_circle(0, 0, 4.5, role=role, width=width)]
    if renderer == "artificial-harmonic":
        return [_path("M 0 -6 L 5 0 L 0 6 L -5 0 Z", role=role, stroke_width=width)]
    if renderer == "scoop":
        return [
            _path(
                "M -5 6 Q -1 5, 5 -6 M 2 -5 L 5 -6 L 4 -2",
                role=role,
                stroke_width=width,
            )
        ]
    if renderer == "plop":
        return [
            _path(
                "M -5 -6 Q -1 -5, 5 6 M 2 5 L 5 6 L 4 2", role=role, stroke_width=width
            )
        ]
    if renderer == "finger-pad-slide":
        return [
            _path(
                "M -5 -6 Q -1 -5, 5 6 M 2 5 L 5 6 L 4 2",
                role=role,
                stroke_width=width,
            ),
            _circle(
                0,
                -2.5,
                1.8,
                role=role,
                fill="#171717",
                width=0,
            ),
        ]
    if renderer in {"doit", "falloff"}:
        start_y, end_y = (8, -8) if renderer == "doit" else (-8, 8)
        return [_path(f"M -6 {start_y} L 7 {end_y}", role=role, stroke_width=width)]
    if renderer in {"lower-return-slide", "upper-return-slide"}:
        direction = 1 if renderer == "lower-return-slide" else -1
        return [
            _path(
                f"M -6 {-direction * 3} "
                f"Q -6 {direction * 7}, 0 {direction * 7} "
                f"Q 6 {direction * 7}, 6 {-direction * 3} "
                f"M 3 {-direction * 5} L 6 {-direction * 3} L 4 0",
                role=role,
                stroke_width=width,
            )
        ]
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
    if renderer == "string-sweep":
        if instrument_profile == "ruan":
            # The published ruan symbol table uses a pair of small swept arrows
            # with two crossbars each, rather than one oversized generic arrow.
            path = (
                "M -11 -6 L -5 4 M -8 3 L -5 4 L -6 1 "
                "M -11 -2 L -7 -3 M -9 1 L -5 0 "
                "M 0 -6 L 6 4 M 3 3 L 6 4 L 5 1 "
                "M 0 -2 L 4 -3 M 2 1 L 6 0"
            )
        else:
            # Published guzheng notation uses a vertical sweep beside the chord,
            # with three short crossbars at the upper end of the down arrow.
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
    if renderer in ARPEGGIO_RENDERERS:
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
    if renderer in {"guzheng-ornament-up-slide", "guzheng-ornament-down-slide"}:
        direction = 1 if renderer == "guzheng-ornament-up-slide" else -1
        return [
            _path(
                f"M -6 {direction * 6} C -4 {direction}, 0 {-direction * 5}, 6 {-direction * 4} "
                f"M 3 {-direction * 7} L 6 {-direction * 4} L 3 {-direction} "
                f"M -8 {-direction * 4} H -4 M -8 {-direction} H -5",
                role=role,
                stroke_width=width,
            )
        ]
    raise RenderError(f"演奏标记缺少图形实现：{mark_id} ({renderer})")
