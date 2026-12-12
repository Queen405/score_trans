"""绘制一个谱表中的单小节，登记源区间与可编辑区域。"""

from __future__ import annotations

from fractions import Fraction
from typing import Literal

from ....domain.playback_timeline import (
    event_onsets,
)
from ....domain.voices import (
    LaneKey,
    lane_key,
)
from ....models.common.types import InstrumentProfile
from ....models.score import (
    Measure,
)
from .barlines import (
    _active_lane_offset,
    _barline_stroke,
    _draw_barline,
    _inset_barline,
    _measure_bar_offsets,
    _voice_bar_sections,
)
from .beams import _draw_rhythm_lines
from .draw_event import _draw_event_group
from .fonts import (
    font_registry,
)
from .lanes import _lane_probe, _measure_render_lanes
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _MEASURE_ATTRIBUTE_INSET,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
    _Anchor,
    _OpenSpanners,
    _PartLayout,
    _PitchOverrides,
)
from .measure_text import _draw_measure_text
from .positions import _event_positions, _shared_cell_positions
from .primitives import _line, _text, _text_width
from .rhythm_grid import _beat_boundaries
from .scene import PublicationScene, SceneNode
from .style import PublicationStyle
from .visual_events import _multi_rest_axis, _visual_events


def _draw_measure(
    scene: PublicationScene,
    style: PublicationStyle,
    measure: Measure,
    x: float,
    y: float,
    width: float,
    note_index: int,
    spanners: _OpenSpanners,
    *,
    draw_number: bool,
    number_x: float,
    number_baseline: float,
    start_repeat_joined: bool,
    joined_repeat_start: Measure | None,
    repeat_start_x: float | None = None,
    attributes: tuple[tuple[str, float], ...],
    pitch_overrides: _PitchOverrides | None = None,
    draw_tempo: bool,
    draw_terminal: bool,
    tuplet_lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]],
    draw_end_bar: bool = True,
    shared_positions: dict[Fraction, float] | None = None,
    note_groups: dict[Fraction, int] | None = None,
    playback_start: Fraction = Fraction(0),
    playback_tick_offset: int = 0,
    part_index: int = 0,
    part_layout: _PartLayout | None = None,
    end_bar_sections: tuple[tuple[float, float], ...] = (),
    common_shortest: Fraction | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> int:
    # The first visual piece of a long note keeps the tie flag, but
    # its displayed duration excludes the following extension strokes.
    tie_ends = {
        (lane_key(event), start): playback_start + start + event.duration
        for start, event in event_onsets(measure)
        if event.tie_start
    }
    visual_events = _visual_events(measure)
    lane_groups = _measure_render_lanes(visual_events)
    if part_layout is not None and part_layout.lanes:
        lane_groups = [
            [event for event in visual_events if lane_key(event) == key]
            for key in part_layout.lanes
        ]
    bar_top, bar_bottom = _measure_bar_offsets(measure, style)
    if part_layout is not None:
        bar_top, bar_bottom = part_layout.bar_top, part_layout.bar_bottom
    note_baseline = (
        y + style.event_baseline
        if part_layout is None or len(part_layout.lanes) < 2
        else None
    )
    start_bar_x = repeat_start_x if repeat_start_x is not None else x
    start_bar_x = _inset_barline(
        start_bar_x, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
    )
    end_bar_x = _inset_barline(
        x + width, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
    )
    active_bar_sections = (
        _voice_bar_sections(part_layout.lanes, visual_events, style)
        if part_layout is not None
        else ()
    )
    if measure.repeat_start and not start_repeat_joined:
        for top, bottom in active_bar_sections or ((bar_top, bar_bottom),):
            _draw_barline(
                scene,
                start_bar_x,
                y + top,
                y + bottom,
                style,
                kind="repeat-start",
                note_baseline=note_baseline,
            )
    if draw_number:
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
                y + number_baseline,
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
    if draw_tempo and measure.tempo is not None:
        label = f"♩={measure.tempo}"
        left = x + 7
        if draw_number:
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
    for label, baseline in attributes:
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
    # 跳房子括号由 _draw_ending_brackets 在系统级统一绘制（跨小节连线、
    # 跨系统续接），这里不再按小节单独画。
    anchors: list[_Anchor] = []
    # The shared profile reserves notation/attachment ink once. Derived
    # rhythm spans are clipped to these same measure boundaries.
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
    if measure.multi_rest_count > 1:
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
    beat_boundaries = _beat_boundaries(measure) if style.break_beams_at_beat else None
    if lane_groups is None:
        events = sorted(
            enumerate(visual_events),
            key=lambda item: (
                item[1].start if item[1].start is not None else Fraction(item[0]),
                item[0],
            ),
        )
        ordered_events = [event for _source_index, event in events]
        event_positions = (
            [shared_positions[event.start or Fraction(0)] for event in ordered_events]
            if shared_positions
            else _event_positions(
                ordered_events,
                clip_left,
                clip_right,
                measure,
                style,
                common_shortest=common_shortest,
            )
        )
        if shared_positions:
            event_positions = [
                shared_positions.get(event.start or Fraction(0), position)
                for event, position in zip(ordered_events, event_positions, strict=True)
            ]
        note_index = _draw_event_group(
            scene,
            style,
            events,
            event_positions,
            y + style.event_baseline,
            note_index,
            clip_right=clip_right,
            note_groups=note_groups,
            playback_start=playback_start,
            target_key=measure.target_key,
            tie_ends=tie_ends,
            playback_tick_offset=playback_tick_offset,
            part_index=part_index,
            spanners=spanners,
            lane=None,
            measure_left=x,
            measure_right=x + width,
            subtext_offset=0.0,
            anchors=anchors,
            pitch_overrides=pitch_overrides,
            instrument_profile=instrument_profile,
        )
    else:
        # 复调小节：每条声线独立成行，跨声线用 union onset 对齐，
        # 同一时刻各声线同 x。
        lane_probes: list[Measure | None] = [
            _lane_probe(measure, lane_events) for lane_events in lane_groups
        ]
        lane_positions = shared_positions or _shared_cell_positions(
            lane_probes,
            x,
            width,
            style,
            common_shortest=common_shortest,
        )
        lane_offsets = part_layout.lanes if part_layout is not None else {}
        active_text_offset = _active_lane_offset(visual_events, lane_offsets)
        for lane_rank, lane_events in enumerate(lane_groups):
            if not lane_events:
                continue
            key = lane_key(lane_events[0])
            baseline_offset = lane_offsets.get(key, lane_rank * style.voice_row_gap)
            lane_anchors: list[_Anchor] = []
            events = sorted(
                enumerate(lane_events),
                key=lambda item: (
                    item[1].start if item[1].start is not None else Fraction(item[0]),
                    item[0],
                ),
            )
            ordered_events = [event for _source_index, event in events]
            event_positions = (
                [lane_positions[event.start or Fraction(0)] for event in ordered_events]
                if lane_positions
                else _event_positions(
                    ordered_events,
                    clip_left,
                    clip_right,
                    measure,
                    style,
                    common_shortest=common_shortest,
                )
            )
            if lane_positions:
                event_positions = [
                    lane_positions.get(event.start or Fraction(0), position)
                    for event, position in zip(
                        ordered_events, event_positions, strict=True
                    )
                ]
            note_index = _draw_event_group(
                scene,
                style,
                events,
                event_positions,
                y + style.event_baseline + baseline_offset,
                note_index,
                clip_right=clip_right,
                note_groups=note_groups,
                playback_start=playback_start,
                target_key=measure.target_key,
                tie_ends=tie_ends,
                playback_tick_offset=playback_tick_offset,
                part_index=part_index,
                spanners=spanners,
                lane=key,
                measure_left=x,
                measure_right=x + width,
                # Clear the lower rows that are present in this measure.
                subtext_offset=max(0.0, active_text_offset - baseline_offset),
                anchors=lane_anchors,
                pitch_overrides=pitch_overrides,
                instrument_profile=instrument_profile,
            )
            _draw_rhythm_lines(
                scene, lane_anchors, clip_left, clip_right, style, beat_boundaries
            )
            tuplet_lanes.setdefault((part_index, key), []).append(lane_anchors)
            anchors.extend(lane_anchors)
    if lane_groups is None:
        _draw_rhythm_lines(
            scene, anchors, clip_left, clip_right, style, beat_boundaries
        )
        if anchors:
            tuplet_lanes.setdefault((part_index, None), []).append(anchors)
    text_offset = part_layout.text_offset if part_layout is not None else 0.0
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
        shared_positions=shared_positions,
        pitch_overrides=pitch_overrides,
    )
    if draw_end_bar:
        if joined_repeat_start is not None and part_layout is not None:
            active_bar_sections = _voice_bar_sections(
                part_layout.lanes,
                [*visual_events, *_visual_events(joined_repeat_start)],
                style,
            )
        sections = active_bar_sections or end_bar_sections or ((bar_top, bar_bottom),)
        for top, bottom in sections:
            _draw_barline(
                scene,
                end_bar_x if measure.repeat_end or draw_terminal else x + width,
                y + top,
                y + bottom,
                style,
                kind=(
                    "repeat-both"
                    if joined_repeat_start is not None
                    else "repeat-end"
                    if measure.repeat_end
                    else "terminal"
                    if draw_terminal
                    else "normal"
                ),
                note_baseline=note_baseline,
            )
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


def _draw_syntax_error_mark(
    scene: PublicationScene,
    style: PublicationStyle,
    message: str,
    x: float,
    top: float,
    bottom: float,
    width: float,
    *,
    over_content: bool = False,
) -> None:
    """Outline a recovered measure and label why its content is missing.

    A fully dropped measure is empty, so its label can sit in the middle of the
    box. A dangling marker (for example a slide with no target note) is
    attached to a measure whose notes still render; there the box gets no fill
    and the label moves just above the staff so the notes stay readable.
    """
    inset = 1.5
    label_size = min(style.annotation_size * 1.2, max(10.0, width / 4.0))
    if over_content:
        label_size = min(label_size, 11.5)
        label_x = x + width - 2.0
        label_y = top - 3.0
        label_anchor: Literal["middle", "end"] = "end"
    else:
        label_x = x + width / 2
        label_y = (top + bottom) / 2 + label_size * 0.35
        label_anchor = "middle"
    label_width = _text_width("语法错误", label_size)
    label_pad_x = 4.0
    label_bg_x = (
        label_x - label_width - label_pad_x
        if label_anchor == "end"
        else label_x - label_width / 2 - label_pad_x
    )
    group = SceneNode(
        "g",
        {
            "class": "syntax-error-mark",
            "role": "img",
            "aria-label": f"语法错误：{message}",
            "data-syntax-error": "1",
            "data-syntax-error-over-content": "1" if over_content else "0",
        },
        children=[
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-box",
                    "x": x + inset,
                    "y": top + inset,
                    "width": max(1.0, width - inset * 2),
                    "height": max(1.0, bottom - top - inset * 2),
                    "rx": 3,
                    "fill": "none" if over_content else "#fecaca",
                    "fill-opacity": 0.0 if over_content else 0.35,
                    "stroke": "#dc2626",
                    "stroke-width": 1.2,
                    "stroke-dasharray": "5 3",
                },
            ),
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-label-bg",
                    "x": label_bg_x,
                    "y": label_y - label_size * 1.05,
                    "width": label_width + label_pad_x * 2,
                    "height": label_size * 1.35,
                    "rx": 3,
                    "fill": "#ffffff",
                    "fill-opacity": 0.88,
                },
            ),
            _text(
                "syntax-error-label",
                label_x,
                label_y,
                "语法错误",
                label_size,
                anchor=label_anchor,
                attrs={"fill": "#b91c1c"},
            ),
        ],
    )
    scene.add(group)
