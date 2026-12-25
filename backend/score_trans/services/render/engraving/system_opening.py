"""为整行共享的括号、连接线、反复起点和分谱名确定坐标。"""

from __future__ import annotations

from dataclasses import dataclass

from .barlines import _barline_stroke
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _STAFF_BRACE_WIDTH,
    _STAFF_BRACKET_CONNECTOR_INSET,
    _STAFF_BRACKET_HOOK_RISE,
    _STAFF_BRACKET_HOOK_WIDTH,
    _PartLabel,
    _PartLayout,
    _System,
)
from .header_text import _BoundedTextStyle, _bounded_text
from .primitives import _line, _text
from .scene import PublicationScene, SceneNode
from .staff_groups import (
    _bracket_groups,
    _opening_edges,
    _draw_staff_brace,
    _draw_staff_bracket,
    _opening_geometry,
    _staff_brace_offset,
    _staff_bracket_width,
)
from .style import PublicationStyle


@dataclass(frozen=True, slots=True)
class _Opening:
    connector_x: float
    repeat_x: float
    connected: bool
    label_edges: list[float]


def _draw_opening(
    scene: PublicationScene,
    style: PublicationStyle,
    system: _System,
    y: float,
    part_groups: list[tuple[int, int]],
    brace_groups: set[tuple[int, int]],
) -> _Opening:
    part_count = len(system.parts)
    starts_with_repeat = bool(system.cells) and any(
        measure is not None and measure.repeat_start
        for measure in system.cells[0].measures
    )
    brackets = _bracket_groups(system.parts, part_groups)
    connected = part_count > 1 or bool(brackets)
    connector_x, stem_x, repeat_x = _opening_geometry(
        style,
        connected,
        bool(brackets),
        starts_with_repeat,
        has_brace=bool(brace_groups),
    )
    width = _staff_bracket_width(style)
    hook_rise = width * _STAFF_BRACKET_HOOK_RISE
    connector_inset = hook_rise + width * _STAFF_BRACKET_CONNECTOR_INSET
    nested = brace_groups.difference(brackets)
    brace_left = (stem_x if nested else connector_x) - _staff_brace_offset(style)

    def opening_span(part: _PartLayout) -> tuple[float, float]:
        top, bottom = (
            part.ordinary_bar_span
            if not starts_with_repeat and part.ordinary_bar_span is not None
            else (part.bar_top, part.bar_bottom)
        )
        return y + part.offset + top, y + part.offset + bottom

    if connected:
        top = opening_span(system.parts[0])[0]
        bottom = opening_span(system.parts[-1])[1]
        brace_inset = min(
            max(2.5, style.note_size * 0.19) * 0.67, style.note_size * 0.25
        )
        if brackets and brackets[0][0] == 0 and brackets[0] not in brace_groups:
            top += connector_inset
        elif brace_groups:
            top += brace_inset
        if (
            brackets
            and brackets[-1][1] == part_count
            and brackets[-1] not in brace_groups
        ):
            bottom -= connector_inset
        elif brace_groups:
            bottom -= brace_inset
        scene.add(
            _line(
                "system-connector",
                connector_x,
                top,
                connector_x,
                bottom,
                style.stroke_width,
            )
        )
    hook_tip = stem_x + width * _STAFF_BRACKET_HOOK_WIDTH
    if starts_with_repeat:
        hook_tip = min(
            hook_tip,
            repeat_x - _barline_stroke(style) * _BARLINE_THICK_RATIO / 2 - 0.5,
        )
    for group_start, group_end in [*brackets, *sorted(nested)]:
        first, last = system.parts[group_start], system.parts[group_end - 1]
        top, bottom = opening_span(first)[0], opening_span(last)[1]
        if (group_start, group_end) in brace_groups:
            _draw_staff_brace(
                scene, brace_left, top, bottom, style.note_size * _STAFF_BRACE_WIDTH
            )
            continue
        _draw_staff_bracket(
            scene, stem_x, top + hook_rise, bottom - hook_rise, width, tip=hook_tip
        )

    edges = _opening_edges(
        part_count, brace_groups, brackets, (brace_left, stem_x, connector_x)
    )
    return _Opening(connector_x, repeat_x, connected, edges)


def _above_part_name_nodes(
    style: PublicationStyle, name: _PartLabel, x: float, staff_y: float
) -> list[SceneNode]:
    left = name.above_left
    right = min(style.page_width - 1.0, style.page_width - style.margin_right)
    return [
        _bounded_text(
            x,
            staff_y + baseline,
            line,
            _BoundedTextStyle(
                "part-name" if len(name.above) == 1 else "part-name-line",
                name.size,
                left,
                right,
            ),
        )
        for line, baseline in name.above
    ]


def _draw_part_name(
    scene: PublicationScene,
    style: PublicationStyle,
    part: _PartLayout,
    x: float,
    staff_y: float,
    label_edge: float,
) -> None:
    name = part.name
    if name is None:
        return
    if name.above:
        nodes = _above_part_name_nodes(style, name, x, staff_y)
        scene.add(
            nodes[0]
            if len(nodes) == 1
            else SceneNode(
                "g",
                {"class": "part-name", "aria-label": name.text},
                children=nodes,
            )
        )
    else:
        scene.add(
            _text(
                "part-name",
                label_edge - 6.0,
                staff_y + part.bar_top + name.size * 0.78,
                name.text,
                name.size,
                anchor="end",
            )
        )
