"""计算小节线与节奏线的裁剪区域，绘制小节头、反复线和长休止。"""

from __future__ import annotations

from dataclasses import dataclass

from ....domain.voices import LaneKey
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
from .fonts import font_registry
from .layout_types import (
    _BARLINE_GAP_RATIO,
    _BARLINE_THICK_RATIO,
    _MEASURE_ATTRIBUTE_INSET,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
    _Anchor,
    _PartLayout,
)
from .primitives import _text
from .rest_bar import RestBar
from .scene import PublicationScene
from .style import PublicationStyle
from .visual_events import _visual_events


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
class EventPlacement:
    """一次落笔所需的水平位置和边界，整小节休止随小节居中。"""

    x: float
    right_limit: float
    bounds: tuple[float, float]
    rest_bar: RestBar | None = None


@dataclass(frozen=True, slots=True)
class _BarEdges:
    start: float
    end: float
    clip_left: float
    clip_right: float
    baseline: float | None
    sections: tuple[tuple[float, float], ...]
    rest_bar: RestBar | None

    def place(self, frame: MeasureFrame, event: Event, x: float) -> EventPlacement:
        left, right = frame.x, frame.x + frame.width
        if event.measure_rest and self.rest_bar is not None:
            return EventPlacement(
                self.rest_bar.center, self.clip_right, (left, right), self.rest_bar
            )
        inset = 0.0 if frame.style.measures_per_system else frame.style.barline_gutter
        return EventPlacement(x, self.clip_right, (left + inset, right - inset))


def _bar_edges(
    frame: MeasureFrame, bars: BarPlan, visual_events: list[Event]
) -> _BarEdges:
    style, measure, part_layout = frame.style, frame.measure, frame.part_layout
    x, y, width = frame.x, frame.y, frame.width
    note_baseline = y + style.event_baseline if len(part_layout.lanes) < 2 else None
    start_bar_x = bars.repeat_start_x if bars.repeat_start_x is not None else x
    barline_stroke = _barline_stroke(style)
    thick = barline_stroke * _BARLINE_THICK_RATIO
    start_bar_x = _inset_barline(start_bar_x, style.page_width, thick)
    end_bar_x = _inset_barline(x + width, style.page_width, thick)
    active_bar_sections = _voice_bar_sections(part_layout.lanes, visual_events, style)
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    rest_left = x + barline_stroke / 2
    rest_right = x + width - barline_stroke / 2
    if measure.repeat_start:
        dots = (_REPEAT_START_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
        clip_left = max(clip_left, start_bar_x + dots + style.accidental_clearance)
        rest_left = clip_left
    if measure.repeat_end:
        dots = (_REPEAT_END_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
        clip_right = min(clip_right, end_bar_x - dots - style.accidental_clearance)
        rest_right = clip_right
    elif bars.draw_terminal:
        rest_right = end_bar_x - thick / 2 - (_BARLINE_GAP_RATIO + 1) * barline_stroke

    rest_bar = None
    if measure.multi_rest_count > 1 or any(e.measure_rest for e in visual_events):
        rest_bar = RestBar.fit(rest_left, rest_right, style.note_size)

    return _BarEdges(
        start_bar_x,
        end_bar_x,
        clip_left,
        clip_right,
        note_baseline,
        active_bar_sections,
        rest_bar,
    )


def _draw_start_bar(
    scene: PublicationScene, frame: MeasureFrame, bars: BarPlan, edges: _BarEdges
) -> None:
    if not frame.measure.repeat_start or bars.start_repeat_joined:
        return
    part = frame.part_layout
    for top, bottom in edges.sections or ((part.bar_top, part.bar_bottom),):
        _draw_barline(
            scene,
            edges.start,
            frame.y + top,
            frame.y + bottom,
            frame.style,
            kind="repeat-start",
            note_baseline=edges.baseline,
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
