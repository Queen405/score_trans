"""绘制一个谱表中的单小节，登记源区间与可编辑区域。"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ....domain.playback_timeline import (
    event_onsets,
)
from ....domain.voices import (
    lane_key,
)
from ....models.common.types import InstrumentProfile
from ....models.score import (
    Event,
)
from .barlines import (
    _active_lane_offset,
    _draw_barline,
)
from .beams import _draw_rhythm_lines
from .draw_event import _draw_event_group
from .lanes import _lane_probe, _measure_render_lanes
from .layout_types import (
    _Anchor,
    _OpenSpanners,
    _PitchOverrides,
)
from .measure_frame import (
    BarPlan,
    MeasureFrame,
    MeasureLabels,
    TupletLanes,
    _bar_edges,
    _BarEdges,
    _draw_end_bar,
    _draw_labels,
    _draw_multi_rest,
)
from .measure_text import _draw_measure_text
from .positions import _event_positions, _shared_cell_positions
from .rhythm_grid import _beat_boundaries
from .scene import PublicationScene
from .syntax_marks import _draw_syntax_error_mark
from .visual_events import _visual_events


@dataclass(frozen=True, slots=True, kw_only=True)
class NoteGrid:
    """不同声部按共享拍点对齐，播放编号按整谱的起拍位置计算。"""

    part_index: int
    shared_positions: dict[Fraction, float] | None
    note_groups: dict[Fraction, int] | None
    playback_start: Fraction
    playback_tick_offset: int
    pitch_overrides: _PitchOverrides | None
    common_shortest: Fraction | None
    instrument_profile: InstrumentProfile


def _draw_lanes(
    scene: PublicationScene,
    frame: MeasureFrame,
    grid: NoteGrid,
    edges: _BarEdges,
    visual_events: list[Event],
    note_index: int,
    spanners: _OpenSpanners,
    tuplet_lanes: TupletLanes,
) -> tuple[int, list[_Anchor]]:
    style, measure, part_layout = frame.style, frame.measure, frame.part_layout
    clip_left, clip_right = edges.clip_left, edges.clip_right
    x, y, width = frame.x, frame.y, frame.width
    playback_start = grid.playback_start
    # The first visual piece of a long note keeps the tie flag, but
    # its displayed duration excludes the following extension strokes.
    tie_ends = {
        (lane_key(event), start): playback_start + start + event.duration
        for start, event in event_onsets(measure)
        if event.tie_start
    }
    lane_groups = _measure_render_lanes(visual_events)
    if part_layout.lanes:
        lane_groups = [
            [event for event in visual_events if lane_key(event) == key]
            for key in part_layout.lanes
        ]
    beat_boundaries = _beat_boundaries(measure) if style.break_beams_at_beat else None

    anchors: list[_Anchor] = []
    positions = grid.shared_positions
    if lane_groups is None:
        lanes = [(None, visual_events, 0.0)]
        text_offset = 0.0
    else:
        # 复调声线可能有空行。保留其排名，避免后续声线向上漂移。
        offsets = part_layout.lanes
        text_offset = _active_lane_offset(visual_events, offsets)
        positions = positions or _shared_cell_positions(
            [_lane_probe(measure, group) for group in lane_groups],
            x,
            width,
            style,
            common_shortest=grid.common_shortest,
        )
        lanes = [
            (
                lane_key(group[0]),
                group,
                offsets.get(lane_key(group[0]), rank * style.voice_row_gap),
            )
            for rank, group in enumerate(lane_groups)
            if group
        ]

    for key, events_in_lane, baseline_offset in lanes:
        lane_anchors: list[_Anchor] = []
        events = sorted(
            enumerate(events_in_lane),
            key=lambda item: (
                item[1].start if item[1].start is not None else Fraction(item[0]),
                item[0],
            ),
        )
        ordered_events = [event for _source_index, event in events]
        event_positions = (
            [positions[event.start or Fraction(0)] for event in ordered_events]
            if positions
            else _event_positions(
                ordered_events,
                clip_left,
                clip_right,
                measure,
                style,
                common_shortest=grid.common_shortest,
            )
        )
        note_index = _draw_event_group(
            scene,
            style,
            events,
            event_positions,
            y + style.event_baseline + baseline_offset,
            note_index,
            clip_right=clip_right,
            note_groups=grid.note_groups,
            playback_start=playback_start,
            target_key=measure.target_key,
            tie_ends=tie_ends,
            playback_tick_offset=grid.playback_tick_offset,
            part_index=grid.part_index,
            spanners=spanners,
            lane=key,
            measure_left=x,
            measure_right=x + width,
            # Clear the lower rows that are present in this measure.
            subtext_offset=max(0.0, text_offset - baseline_offset),
            anchors=lane_anchors,
            pitch_overrides=grid.pitch_overrides,
            instrument_profile=grid.instrument_profile,
        )
        _draw_rhythm_lines(
            scene, lane_anchors, clip_left, clip_right, style, beat_boundaries
        )
        if key is not None or lane_anchors:
            tuplet_lanes.setdefault((grid.part_index, key), []).append(lane_anchors)
        anchors.extend(lane_anchors)
    return note_index, anchors


def _draw_measure(
    scene: PublicationScene,
    frame: MeasureFrame,
    labels: MeasureLabels,
    bars: BarPlan,
    grid: NoteGrid,
    note_index: int,
    spanners: _OpenSpanners,
    tuplet_lanes: TupletLanes,
) -> int:
    """按画面层次依次提交小节线、音符、随音符定位的文字和错误标记。"""
    style, measure, part_layout = frame.style, frame.measure, frame.part_layout
    x, y, width = frame.x, frame.y, frame.width
    visual_events = _visual_events(measure)
    edges = _bar_edges(frame, bars.repeat_start_x, visual_events)
    bar_top, bar_bottom = part_layout.bar_top, part_layout.bar_bottom
    if measure.repeat_start and not bars.start_repeat_joined:
        for top, bottom in edges.sections or ((bar_top, bar_bottom),):
            _draw_barline(
                scene,
                edges.start,
                y + top,
                y + bottom,
                style,
                kind="repeat-start",
                note_baseline=edges.baseline,
            )

    _draw_labels(scene, frame, labels, edges.start)
    if measure.multi_rest_count > 1:
        _draw_multi_rest(scene, frame, edges)
    note_index, anchors = _draw_lanes(
        scene, frame, grid, edges, visual_events, note_index, spanners, tuplet_lanes
    )
    text_offset = part_layout.text_offset
    # 事件最终 x 坐标跨度表（共享定位/复调/拥挤回退等路径后的真实位置），
    # 供歌词/注解按 start 查找覆盖事件精确锚定。stable sort 保证同 start
    # 时先画的声线（歌词所在的 voice 1）优先。
    drawn_spans = sorted(
        (
            anchor.event.start,
            anchor.event.start + anchor.event.duration,
            anchor.x,
        )
        for anchor in anchors
        if anchor.event.start is not None
    )
    _draw_measure_text(
        scene,
        measure,
        x,
        y + text_offset,
        width,
        style,
        event_spans=drawn_spans,
        shared_positions=grid.shared_positions,
        pitch_overrides=grid.pitch_overrides,
    )
    if bars.draw_end_bar:
        _draw_end_bar(scene, frame, bars, edges, visual_events)
    if measure.syntax_error:
        _draw_syntax_error_mark(
            scene,
            style,
            measure.syntax_error,
            x,
            y + bar_top,
            y + bar_bottom,
            width,
            over_content=bool(visual_events),
        )
    return note_index
