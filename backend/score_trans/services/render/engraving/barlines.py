"""由谱表边界和反复记号共同确定小节线墨迹范围。"""

from __future__ import annotations

from typing import Literal

from ....domain.score.voices import (
    LaneKey,
    lane_key,
)
from ....models.score import (
    Event,
    Measure,
)
from .beams import _rhythm_line_offset
from .duration_layout import _rhythm_line_count
from .layout_types import (
    _BARLINE_GAP_RATIO,
    _BARLINE_THICK_RATIO,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
)
from .pitch_layout import pitch_layouts
from .primitives import _circle, _line
from .scene import PublicationScene
from .style import PublicationStyle


def _measure_bar_offsets(
    measure: Measure, style: PublicationStyle, *, compact: bool = False
) -> tuple[float, float]:
    top = 14.0
    # Multiple staves are separated using their complete visible envelopes.
    # A legacy blank tail below every staff otherwise counts as extra space
    # again when packing parts and deciding how many systems fit on a page.
    bottom = style.event_baseline + style.note_size * 0.4 if compact else 66.0
    for event in measure.events:
        rows = pitch_layouts(event, style)
        notation_top = min((row.note_box.top for row in rows), default=-25.0)
        notation_bottom = max((row.note_box.bottom for row in rows), default=9.0)
        for row in rows:
            if row.accidental_box is not None:
                notation_top = min(notation_top, row.accidental_box.top)
            for box in row.octave_boxes:
                notation_top = min(notation_top, box.top)
                notation_bottom = max(notation_bottom, box.bottom)
        top = min(top, style.event_baseline + notation_top - 3.0)
        bottom = max(bottom, style.event_baseline + notation_bottom + 4.0)
        rhythm_lines = _rhythm_line_count(event)
        if rhythm_lines:
            base = style.event_baseline + _rhythm_line_offset(event, style)
            bottom = max(
                bottom,
                base + (rhythm_lines - 1) * style.rhythm_line_level_step + 2.0,
            )
    return top, bottom


def _inset_barline(x: float, page_width: float, stroke: float) -> float:
    return max(stroke / 2, min(page_width - stroke / 2, x))


def _active_lane_offset(
    events: list[Event], lane_offsets: dict[LaneKey, float]
) -> float:
    return max(
        (lane_offsets.get(lane_key(event), 0.0) for event in events), default=0.0
    )


def _voice_bar_sections(
    lanes: dict[LaneKey, float],
    visible: list[Event],
    style: PublicationStyle,
) -> tuple[tuple[float, float], ...]:
    if len(lanes) < 2:
        return ()
    offsets = list(lanes.values())
    gap = min(right - left for left, right in zip(offsets, offsets[1:]))
    half_height = min(style.note_size * 0.625, gap * 0.37)
    axis = style.event_baseline - style.note_size * 0.30
    active_lanes = {lane_key(event) for event in visible}
    return tuple(
        (axis + offset - half_height, axis + offset + half_height)
        for key, offset in lanes.items()
        if key in active_lanes
    )


def _barline_stroke(style: PublicationStyle) -> float:
    return max(1.0, 1.25 * style.note_size * 0.065)


def _ordinary_bar_span(
    top: float, bottom: float, note_baseline: float, style: PublicationStyle
) -> tuple[float, float]:
    height = min(1.25 * style.note_size, bottom - top)
    center = note_baseline - style.note_size * 0.30
    top = max(top, min(bottom - height, center - height / 2))
    return top, top + height


def _draw_barline(
    scene: PublicationScene,
    x: float,
    top: float,
    bottom: float,
    style: PublicationStyle,
    *,
    kind: Literal["normal", "terminal", "repeat-start", "repeat-end", "repeat-both"],
    note_baseline: float | None = None,
) -> None:
    thin = _barline_stroke(style)
    if note_baseline is not None:
        top, bottom = _ordinary_bar_span(top, bottom, note_baseline, style)

    if kind == "normal":
        x = _inset_barline(x, style.page_width, thin)
        lines = ((x, thin),)
        cls = "measure"
    else:
        thick = _BARLINE_THICK_RATIO * thin
        x = _inset_barline(x, style.page_width, thick)
        gap = _BARLINE_GAP_RATIO * thin + (thin + thick) / 2
        direction = 1 if kind == "repeat-start" else -1
        lines = ((x, thick), (x + direction * gap, thin))
        cls = (
            "measure terminal-barline"
            if kind == "terminal"
            else "measure repeat-barline"
        )
        dot_offsets = {
            "repeat-start": (_REPEAT_START_DOT_OFFSET,),
            "repeat-end": (-_REPEAT_END_DOT_OFFSET,),
            "repeat-both": (-_REPEAT_END_DOT_OFFSET, 3.9),
        }
        for offset in dot_offsets.get(kind, ()):
            dot_x = x + offset * thin
            for position in (0.38, 0.62):
                scene.add(
                    _circle(
                        "repeat-dot",
                        dot_x,
                        top + (bottom - top) * position,
                        _REPEAT_DOT_RADIUS_RATIO * thin,
                        fill=True,
                    )
                )

    for line_x, stroke in lines:
        node = _line(cls, line_x, top, line_x, bottom, stroke)
        node.attrs["stroke-linecap"] = "butt"
        scene.add(node)
