"""将演奏记号映射到字体或路径，按照乐谱比例确定绘制范围。"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ....domain.notation.performance_marks import get_performance_mark
from ....models.common.errors import RenderError
from ....models.common.types import InstrumentProfile
from .fonts import font_registry
from .mark_paths import (
    STRAIGHT_SLIDES,
    RETURN_SLIDES,
    FLOWER,
    arpeggio,
    guzheng_marks,
    slide_marks,
    string_sweep,
    three_slashes,
)
from .mark_primitives import _BASE_SIZE, _circle, _path, _primitive_bounds, _text
from .scene import BBox, SceneNode
from .style import NOTATION_DOT_SCALE, PublicationStyle

ARPEGGIO_RENDERERS = frozenset({"arpeggio", "ascending-arpeggio", "reverse-arpeggio"})
_SLIDE_INK = STRAIGHT_SLIDES | RETURN_SLIDES | {FLOWER, "finger-pad-slide"}
_ACTUAL_INK = ARPEGGIO_RENDERERS | _SLIDE_INK | {"staccato", "three-slash"}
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
    if renderer in _SLIDE_INK:
        return style.note_size / 32.0
    return 1.0 if renderer == "three-slash" else style.annotation_size / _BASE_SIZE


@dataclass(frozen=True, slots=True)
class MarkContext:
    instrument_profile: InstrumentProfile = "general"
    content_height: float | None = None
    sweep_step: int = 0

    def local(self, factor: float) -> MarkContext:
        if not self.content_height:
            return self
        return replace(self, content_height=self.content_height / factor)


def mark_graphic_box(
    mark_id: str,
    style: PublicationStyle,
    *,
    context: MarkContext = MarkContext(),
) -> BBox:
    """Return the mark ink box in the event coordinate system."""

    spec = _spec(mark_id)
    factor = _graphic_scale(spec.renderer, style)
    if spec.renderer in _TEXT_RENDERERS:
        return spec.box.scaled(factor)
    mark = get_performance_mark(mark_id)
    assert mark is not None
    primitives = _primitive_nodes(
        spec.renderer, mark_id, "technical", style, context.local(factor)
    )
    actual = _primitive_bounds(primitives)
    if spec.renderer in _ACTUAL_INK:
        return actual.scaled(factor)
    width = max(actual.width, mark.visual_width)
    height = max(actual.height, mark.visual_height)
    centered = BBox(
        actual.x + (actual.width - width) / 2,
        actual.y + (actual.height - height) / 2,
        width,
        height,
    )
    return centered.scaled(factor)


def build_mark_graphic(
    mark_id: str,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    role: str,
    source_attrs: dict[str, str | float | int],
    context: MarkContext = MarkContext(),
) -> SceneNode:
    """Build one deterministic, semantically-addressable performance mark."""

    spec = _spec(mark_id)
    factor = _graphic_scale(spec.renderer, style)
    # 阮扫弦与排版共用通用占位框，绘制时再选择阮专用笔画。
    layout_context = MarkContext(
        "guzheng" if context.instrument_profile == "guzheng" else "general",
        context.content_height,
    )
    local_box = mark_graphic_box(mark_id, style, context=layout_context)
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
    children = _primitive_nodes(
        spec.renderer, mark_id, role, style, context.local(factor)
    )
    return SceneNode("g", attrs, children=children)


def _simple_mark(
    renderer: str, role: str, style: PublicationStyle, context: MarkContext
) -> list[SceneNode]:
    width = style.stroke_width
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
        return [three_slashes(style.note_size, role)]
    if renderer == "natural-harmonic":
        circles = [_circle(0, 0, 4.5, role=role, width=width)]
        if context.instrument_profile == "guzheng":
            circles.append(_circle(0, 0, 1.45, role=role, fill="#171717", width=0))
        return circles
    return [_path("M 0 -6 L 5 0 L 0 6 L -5 0 Z", role=role, stroke_width=width)]


def _primitive_nodes(
    renderer: str,
    mark_id: str,
    role: str,
    style: PublicationStyle,
    context: MarkContext,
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
    if renderer in {
        "staccato",
        "three-slash",
        "natural-harmonic",
        "artificial-harmonic",
    }:
        return _simple_mark(renderer, role, style, context)
    instrument_profile = context.instrument_profile
    content_height = context.content_height
    if renderer in ARPEGGIO_RENDERERS:
        return arpeggio(renderer, role, style, content_height)
    if renderer == "string-sweep":
        return string_sweep(role, width, instrument_profile, content_height)

    nodes = (
        guzheng_marks(renderer, role, width, context.sweep_step)
        if renderer.startswith("guzheng-")
        else slide_marks(renderer, role, width, instrument_profile == "guzheng")
    )
    if nodes is not None:
        return nodes
    raise RenderError(f"演奏标记缺少图形实现：{mark_id} ({renderer})")
