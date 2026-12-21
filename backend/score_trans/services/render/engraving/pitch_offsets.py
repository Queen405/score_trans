"""根据八度点与和弦行的实际墨迹计算纵向偏移。"""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from ....domain.score.voices import (
    LaneKey,
    lane_key,
)
from ....models.score import (
    Event,
)
from .beams import _draw_rhythm_lines
from .cells import _spacing_profile
from .duration_layout import _rhythm_line_count
from .geometry_types import InkBox, PitchLayout
from .layout_types import _Anchor, _Cell, _PitchOverrides
from .pitch_layout import pitch_layouts
from .rhythm_grid import _beat_boundaries
from .scene import BBox, PublicationScene
from .style import PublicationStyle
from .visual_events import _visual_events


def _event_pitch_override(
    overrides: _PitchOverrides | None, event: Event
) -> tuple[PitchLayout, ...] | None:
    if not overrides or not any(pitch.octave < 0 for pitch in event.pitches):
        return None
    return overrides.get((lane_key(event), event.start or Fraction(0)))


def _measure_low_octave_positions(
    cell: _Cell,
    part_index: int,
    width: float,
    style: PublicationStyle,
    keys: list[LaneKey],
) -> _PitchOverrides:
    if (
        part_index >= len(cell.measures)
        or (measure := cell.measures[part_index]) is None
    ):
        return {}
    if not any(pitch.octave < 0 for event in measure.events for pitch in event.pitches):
        return {}
    if not any(event.beams or _rhythm_line_count(event) for event in measure.events):
        return {}
    events = sorted(
        _visual_events(measure), key=lambda event: event.start or Fraction(0)
    )
    lanes = (
        [[event for event in events if lane_key(event) == key] for key in keys]
        if keys
        else [events]
    )
    gutter = style.barline_gutter
    profile = cell.spacing or _spacing_profile(cell.measures, style)
    positions = profile.positions(
        gutter + cell.edge_left, width - gutter - cell.edge_right
    )
    repeat_gutter = min(12.0, max(10.0, gutter - 3.0)) + 3.0
    left = max(gutter, repeat_gutter if measure.repeat_start else 0.0)
    right = width - max(gutter, repeat_gutter if measure.repeat_end else 0.0)
    boundaries = _beat_boundaries(measure) if style.break_beams_at_beat else None
    overrides: _PitchOverrides = {}
    for lane in lanes:
        anchors = [
            _Anchor(positions[event.start or Fraction(0)], 0.0, BBox(0, 0, 0, 0), event)
            for event in lane
        ]
        # Reuse the drawn spans so explicit hooks, clipping and tuplets take
        # exactly the same path when measuring the space for low octave dots.
        probe = PublicationScene(width, 0.0, 0)
        _draw_rhythm_lines(probe, anchors, left, right, style, boundaries)
        segments = [
            (
                float(line.attrs["x1"]),
                float(line.attrs["x2"]),
                float(line.attrs["y1"]) + float(line.attrs["stroke-width"]) / 2,
            )
            for line in probe.nodes
        ]
        if not segments:
            continue
        for anchor in anchors:
            event = anchor.event
            if not any(pitch.octave < 0 for pitch in event.pitches):
                continue
            original = pitch_layouts(event, style)
            rows = list(original)
            lowest = rows[-1]
            if lowest.pitch.octave >= 0:
                continue
            first = lowest.octave_boxes[0]
            beam_bottom = max(
                (
                    bottom
                    for start, stop, bottom in segments
                    if start < anchor.x + first.right and anchor.x + first.left < stop
                ),
                default=-math.inf,
            )
            clearance = (
                style.chord_attachment_clearance
                if len(rows) > 1
                else style.event_clearance
            )
            shift = max(0.0, beam_bottom + clearance - first.top)
            if shift > 0:
                rows[-1] = replace(
                    lowest,
                    octave_boxes=tuple(
                        InkBox(box.left, box.top + shift, box.right, box.bottom + shift)
                        for box in lowest.octave_boxes
                    ),
                )
            if tuple(rows) != original:
                overrides[(lane_key(event), event.start or Fraction(0))] = tuple(rows)
    return overrides
