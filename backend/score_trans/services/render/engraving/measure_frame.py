"""计算小节线与节奏线的裁剪区域，绘制小节头、反复线和长休止。"""

from __future__ import annotations

from dataclasses import dataclass

from ....domain.voices import (
    LaneKey,
)
from ....models.score import (
    Event,
    Measure,
)
from .barlines import (
    _barline_stroke,
    _draw_barline,
    _inset_barline,
    _voice_bar_sections,
)
from .fonts import (
    font_registry,
)
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _MEASURE_ATTRIBUTE_INSET,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
    _Anchor,
    _PartLayout,
)
from .primitives import _line, _text
from .scene import PublicationScene
from .style import PublicationStyle
from .visual_events import _multi_rest_axis, _visual_events


@dataclass(frozen=True, slots=True)
class MeasureFrame:
    """单个谱表内的绘制坐标。纵坐标以该谱表的顶部为原点。"""

    style: PublicationStyle
    measure: Measure
    x: float
    y: float
    width: float
    part_layout: _PartLayout


@dataclass(frozen=True, slots=True, kw_only=True)
class MeasureLabels:
    draw_number: bool
    number_x: float
    number_baseline: float
    attributes: tuple[tuple[str, float], ...]
    draw_tempo: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class BarPlan:
    start_repeat_joined: bool
    joined_repeat_start: Measure | None
    repeat_start_x: float | None
    draw_terminal: bool
    draw_end_bar: bool
    end_bar_sections: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class _BarEdges:
    start: float
    end: float
    clip_left: float
    clip_right: float
    baseline: float | None
    sections: tuple[tuple[float, float], ...]


def _bar_edges(
    frame: MeasureFrame, repeat_start_x: float | None, visual_events: list[Event]
) -> _BarEdges:
    style, measure, part_layout = frame.style, frame.measure, frame.part_layout
    x, y, width = frame.x, frame.y, frame.width
    note_baseline = y + style.event_baseline if len(part_layout.lanes) < 2 else None
    start_bar_x = repeat_start_x if repeat_start_x is not None else x
    start_bar_x = _inset_barline(
        start_bar_x, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
    )
    end_bar_x = _inset_barline(
        x + width, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
    )
    active_bar_sections = _voice_bar_sections(part_layout.lanes, visual_events, style)
    barline_stroke = _barline_stroke(style)
    clip_left = x + max(
        style.barline_gutter,
        start_bar_x
        - x
        + (_REPEAT_START_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
        + style.accidental_clearance
        if measure.repeat_start
        else 0.0,
    )
    clip_right = (
        x
        + width
        - max(
            style.barline_gutter,
            x
            + width
            - end_bar_x
            + (_REPEAT_END_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
            + style.accidental_clearance
            if measure.repeat_end
            else 0.0,
        )
    )

    return _BarEdges(
        start_bar_x,
        end_bar_x,
        clip_left,
        clip_right,
        note_baseline,
        active_bar_sections,
    )


def _draw_labels(
    scene: PublicationScene,
    frame: MeasureFrame,
    labels: MeasureLabels,
    start_bar_x: float,
) -> None:
    style, measure = frame.style, frame.measure
    x, y, width = frame.x, frame.y, frame.width
    number_x = labels.number_x
    if labels.draw_number:
        if measure.repeat_start:
            number_x = start_bar_x
        label = str(measure.display_number)
        ink_left, _, ink_right, _ = font_registry().ink_bounds(
            label, style.measure_number_size, style.score_label_weight
        )
        scene.add(
            _text(
                "measure-no",
                max(1.0 - ink_left, number_x - (ink_left + ink_right) / 2),
                y + labels.number_baseline,
                label,
                style.measure_number_size,
                weight=style.score_label_weight,
            )
        )
    repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
    if repeat_count > 1:
        scene.add(
            _text(
                "repeat-count",
                x + width - 7,
                y - 9,
                f"*{repeat_count}",
                style.measure_number_size,
                anchor="end",
                weight=style.score_label_weight,
            )
        )
    if labels.draw_tempo and measure.tempo is not None:
        label = f"♩={measure.tempo}"
        left = x + 7
        if labels.draw_number:
            left += (
                font_registry().measure(
                    str(measure.display_number),
                    style.measure_number_size,
                    style.score_label_weight,
                )
                + 6
            )
        right = x + width - 7
        if repeat_count > 1:
            right -= (
                font_registry().measure(
                    f"*{repeat_count}",
                    style.measure_number_size,
                    style.score_label_weight,
                )
                + 6
            )
        scene.add(
            _text(
                "tempo-mark",
                (left + right) / 2,
                y - 9,
                label,
                style.annotation_size,
                anchor="middle",
                weight=style.score_label_weight,
            )
        )
    for label, baseline in labels.attributes:
        scene.add(
            _text(
                "measure-attribute",
                x + _MEASURE_ATTRIBUTE_INSET,
                y + baseline,
                label,
                style.annotation_size,
                weight=style.score_label_weight,
            )
        )


def _draw_multi_rest(
    scene: PublicationScene, frame: MeasureFrame, edges: _BarEdges
) -> None:
    style, measure, y = frame.style, frame.measure, frame.y
    clip_left, clip_right = edges.clip_left, edges.clip_right
    size = style.note_size
    axis = y + _multi_rest_axis(style)
    center = (clip_left + clip_right) / 2
    half = min(size * 1.5, (clip_right - clip_left) / 2)
    cap = size * 0.325
    strokes = [
        _line(
            "multi-rest-bar",
            center - half,
            axis,
            center + half,
            axis,
            size * 0.24,
        )
    ]
    strokes.extend(
        _line("multi-rest-cap", edge, axis - cap, edge, axis + cap, size * 0.12)
        for edge in (center - half, center + half)
    )
    for stroke in strokes:
        stroke.attrs["stroke"] = "#171717"
        scene.add(stroke)
    scene.add(
        _text(
            "multi-rest-count",
            center,
            axis - cap - size * 0.07,
            str(measure.multi_rest_count),
            size,
            anchor="middle",
            font=style.note_font_face,
            weight=style.note_font_weight,
        )
    )


def _draw_end_bar(
    scene: PublicationScene,
    frame: MeasureFrame,
    bars: BarPlan,
    edges: _BarEdges,
    visual_events: list[Event],
) -> None:
    style, measure, part_layout = frame.style, frame.measure, frame.part_layout
    x, y, width = frame.x, frame.y, frame.width
    active_bar_sections = edges.sections
    bar_top, bar_bottom = part_layout.bar_top, part_layout.bar_bottom
    if bars.joined_repeat_start is not None:
        active_bar_sections = _voice_bar_sections(
            part_layout.lanes,
            [*visual_events, *_visual_events(bars.joined_repeat_start)],
            style,
        )
    sections = active_bar_sections or bars.end_bar_sections or ((bar_top, bar_bottom),)
    for top, bottom in sections:
        _draw_barline(
            scene,
            edges.end if measure.repeat_end or bars.draw_terminal else x + width,
            y + top,
            y + bottom,
            style,
            kind=(
                "repeat-both"
                if bars.joined_repeat_start is not None
                else "repeat-end"
                if measure.repeat_end
                else "terminal"
                if bars.draw_terminal
                else "normal"
            ),
            note_baseline=edges.baseline,
        )


TupletLanes = dict[tuple[int, LaneKey | None], list[list[_Anchor]]]
