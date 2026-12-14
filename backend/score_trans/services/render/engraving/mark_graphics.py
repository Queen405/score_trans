"""将演奏记号映射到字体或路径，按照乐谱比例确定绘制范围。"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ....domain.performance_marks import get_performance_mark
from ....models.common.errors import RenderError
from ....models.common.types import InstrumentProfile
from .fonts import font_registry
from .mark_paths import arpeggio, guzheng_marks, slide_marks, string_sweep
from .mark_primitives import _BASE_SIZE, _circle, _path, _primitive_bounds, _text
from .scene import BBox, SceneNode
from .style import NOTATION_DOT_SCALE, PublicationStyle

ARPEGGIO_RENDERERS = frozenset({"arpeggio", "ascending-arpeggio", "reverse-arpeggio"})
_ACTUAL_INK = ARPEGGIO_RENDERERS | {"staccato", "three-slash"}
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


def mark_style(
    mark_id: str, style: PublicationStyle, *, chord: bool
) -> PublicationStyle:
    """和弦轮指按和弦数字的纵向字号等比缩放。"""
    if chord and mark_id == "tremolo":
        return replace(style, note_size=style.note_size * style.chord_scale_y)
    return style


def _graphic_scale(renderer: str, style: PublicationStyle) -> float:
    return 1.0 if renderer == "three-slash" else style.annotation_size / _BASE_SIZE


def _three_slashes(size: float, role: str) -> SceneNode:
    """以左端和中间斜线的中心高度为原点，三笔从左下向右上平行排列。"""
    width, half_rise, step = size * 0.34, size * 0.09, size * 0.12
    path = " ".join(
        f"M 0 {y + half_rise:g} L {width:g} {y - half_rise:g}"
        for y in (-step, 0.0, step)
    )
    return _path(path, role=role, stroke_width=max(1.0, size * 0.06))


def mark_graphic_box(
    mark_id: str,
    style: PublicationStyle,
    *,
    content_height: float | None = None,
) -> BBox:
    """Return the mark ink box in the event coordinate system."""

    spec = _spec(mark_id)
    factor = _graphic_scale(spec.renderer, style)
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
    if spec.renderer in _ACTUAL_INK:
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
    factor = _graphic_scale(spec.renderer, style)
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
        return [_three_slashes(style.note_size, role)]
    if renderer == "natural-harmonic":
        return [_circle(0, 0, 4.5, role=role, width=width)]
    if renderer == "artificial-harmonic":
        return [_path("M 0 -6 L 5 0 L 0 6 L -5 0 Z", role=role, stroke_width=width)]

    if renderer in ARPEGGIO_RENDERERS:
        return arpeggio(renderer, role, style, content_height)
    if renderer == "string-sweep":
        return string_sweep(role, width, instrument_profile, content_height)

    nodes = (
        guzheng_marks(renderer, role, width)
        if renderer.startswith("guzheng-")
        else slide_marks(renderer, role, width)
    )
    if nodes is not None:
        return nodes
    raise RenderError(f"演奏标记缺少图形实现：{mark_id} ({renderer})")
