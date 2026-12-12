"""由音符、连线、符杠和连音组的墨迹确定各声线的基线间距。"""

from __future__ import annotations

from dataclasses import replace

from ....domain.voices import (
    LaneKey,
    lane_key,
)
from ....models.score import Event, Measure
from .barlines import (
    _measure_bar_offsets,
)
from .beams import _rhythm_line_offset
from .duration_layout import _rhythm_line_count
from .geometry import measure_event_ink
from .geometry_types import PitchLayout
from .lanes import _lane_probe
from .layout_types import (
    _Cell,
    _PitchOverrides,
)
from .pitch_offsets import _event_pitch_override
from .spanners import _slide_above_reserve
from .style import PublicationStyle
from .tuplets import _tuplet_reserve
from .visual_events import _visual_events


def _lane_extents(
    events: list[Event],
    adjusted_pitches: dict[int, tuple[PitchLayout, ...]],
    style: PublicationStyle,
) -> tuple[float, float]:
    boxes = [
        measure_event_ink(
            replace(event, lyric=None),
            style,
            pitch_rows=adjusted_pitches.get(id(event)),
        )
        for event in events
    ]
    top = min((box.top for box in boxes), default=-29.0)
    bottom = max((box.bottom for box in boxes), default=14.0)
    if any(event.slur_start or event.slur_stop for event in events):
        top -= max(30.0, style.slur_height) + style.spanner_base_clearance
    if any(
        event.slide_start or event.slide_stop or event.trill_start or event.trill_stop
        for event in events
    ):
        top -= _slide_above_reserve(style)
    if any(event.tie_start or event.tie_stop for event in events):
        top -= style.note_size * 0.60
    rhythm = [event for event in events if _rhythm_line_count(event) or event.beams]
    if rhythm:
        levels = max(
            max(
                _rhythm_line_count(event),
                max(
                    (int(b.number) for b in event.beams if b.number.isdigit()),
                    default=0,
                ),
            )
            for event in rhythm
        )
        bottom = max(
            bottom,
            max(_rhythm_line_offset(event, style) for event in rhythm)
            + max(0, levels - 1) * style.rhythm_line_level_step
            + style.stroke_width,
        )
    top -= max((_tuplet_reserve(event, style) for event in events), default=0.0)

    return top, bottom


def lane_offsets(
    cells: list[_Cell],
    index: int,
    keys: list[LaneKey],
    pitch_overrides: dict[int, _PitchOverrides],
    style: PublicationStyle,
) -> tuple[list[Event], dict[LaneKey, float]]:
    visual = []
    adjusted_pitches = {}
    for cell in cells:
        if index >= len(cell.measures) or (measure := cell.measures[index]) is None:
            continue
        events = _visual_events(measure)
        visual.extend(events)
        for event in events:
            rows = _event_pitch_override(pitch_overrides.get(cell.index), event)
            if rows is not None:
                adjusted_pitches[id(event)] = rows
    offsets: dict[LaneKey, float] = {}
    previous_bottom = 0.0
    baseline = 0.0
    for rank, key in enumerate(keys):
        events = [event for event in visual if lane_key(event) == key]

        top, bottom = _lane_extents(events, adjusted_pitches, style)
        if rank:
            safe_distance = previous_bottom - top + style.voice_clearance
            baseline += (
                max(0.0, safe_distance) + style.voice_row_gap
                if style.measures_per_system or style.voice_gap_is_absolute
                else max(style.voice_row_gap, safe_distance)
            )
        offsets[key] = baseline
        previous_bottom = bottom

    return visual, offsets


def staff_bar_limits(
    measures: list[Measure],
    keys: list[LaneKey],
    offsets: dict[LaneKey, float],
    style: PublicationStyle,
    *,
    compact: bool,
) -> tuple[float, float]:
    bar_top = 14.0
    bar_bottom = style.event_baseline + style.note_size * 0.4 if compact else 69.0
    for measure in measures:
        events_in_measure = _visual_events(measure)
        groups = (
            [[e for e in events_in_measure if lane_key(e) == key] for key in keys]
            if keys
            else [events_in_measure]
        )
        for events in groups:
            if not events:
                continue
            offset = offsets.get(lane_key(events[0]), 0.0)
            top, bottom = _measure_bar_offsets(
                _lane_probe(measure, events), style, compact=compact
            )
            bar_top = min(bar_top, top + offset)
            bar_bottom = max(bar_bottom, bottom + offset)

    return bar_top, bar_bottom
