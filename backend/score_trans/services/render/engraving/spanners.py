"""为跨小节和跨行的连线配对。弧线的几何与起止来源分别保留。"""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from ....domain.pitch_spelling import jianpu_pitch_to_written
from ....domain.voices import (
    LaneKey,
)
from ....models.score import (
    JianpuPitch,
)
from .arc_geometry import TIE_BOW_RISE_RATIO, note_arc
from .attachments import note_attachment_top, slur_attachment_top
from .geometry_types import InkBox
from .layout_types import _SPANNER_STROKE, SpanLayout, _Anchor, _OpenSpanners
from .mark_graphics import mark_graphic_box
from .mark_layout import arc_endpoint_inset, mark_layouts
from .pitch_layout import pitch_layouts
from .scene import BBox, PublicationScene, SceneNode
from .span_sources import _register_span_node, _span_attrs
from .style import PublicationStyle
from .wave_outlines import trill_tail_path


def _tie_pitch(pitch: JianpuPitch, key: str) -> tuple[str, Fraction, int]:
    return jianpu_pitch_to_written(pitch.degree, pitch.accidental, pitch.octave, key)


def _tie_shares_pitch(start: _Anchor, stop: _Anchor) -> bool:
    start_pitches = {_tie_pitch(pitch, start.key) for pitch in start.event.pitches}
    return any(
        _tie_pitch(pitch, stop.key) in start_pitches for pitch in stop.event.pitches
    )


def _adjacent_tie(start: _Anchor, stop: _Anchor) -> bool:
    return (
        start.tie_end is not None
        and start.tie_end == stop.onset
        and _tie_shares_pitch(start, stop)
    )


def _route_spanners(
    scene: PublicationScene,
    state: _OpenSpanners,
    anchor: _Anchor,
    left: float,
    right: float,
    style: PublicationStyle,
    *,
    lane: LaneKey = (None, "1"),
) -> None:
    event = anchor.event
    lane_state = state.lane(lane)
    if (lane, "tie") in state.continuations or (lane, "slur") in state.continuations:
        state.row_tops[lane] = min(
            min((box.y for box in anchor.notation_boxes), default=anchor.bbox.y),
            state.row_tops.get(lane, math.inf),
        )
    for kind in ("tie", "slur", "slide", "trill"):
        start = bool(getattr(event, f"{kind}_start"))
        stop = bool(getattr(event, f"{kind}_stop"))
        current = getattr(lane_state, kind)
        source_lane = lane
        if (
            kind == "tie"
            and stop
            and (
                current is None
                or not _tie_shares_pitch(current, anchor)
                or (
                    current.event.voice != event.voice
                    and not _adjacent_tie(current, anchor)
                )
            )
        ):
            # Automatic conversion can collapse a MusicXML voice into the
            # unnumbered melody row on either side of a barline.
            matches = [
                (key, pending.tie)
                for key, pending in state.lanes.items()
                if key != lane
                and pending.tie is not None
                and ((pending.tie.event.voice is None) != (event.voice is None))
                and _adjacent_tie(pending.tie, anchor)
            ]
            if len(matches) == 1:
                source_lane, current = matches[0]
            else:
                if current is not None and current.event.voice == event.voice:
                    lane_state.tie = None
                    state.continuations.discard((lane, "tie"))
                current = None
        if stop and current is not None:
            moved = kind == "tie" and source_lane != lane
            start_anchor = (
                replace(current, y=anchor.y)
                if moved and current.continuation_start
                else current
            )
            node = _spanner(
                kind,
                start_anchor,
                anchor,
                style=style,
                continuation_start=current.continuation_start,
            )
            scene.add(node)
            _register_span_node(scene, node)
            setattr(state.lane(source_lane), kind, None)
            state.continuations.discard((source_lane, kind))
        if start:
            setattr(lane_state, kind, anchor)


def _start_spanner_continuations(
    state: _OpenSpanners,
    left: float,
    baseline: float,
    *,
    lane_offsets: dict[LaneKey, float] | None = None,
) -> None:
    state.row_tops.clear()
    for lane, kind in tuple(state.continuations):
        lane_state = state.lanes.get(lane)
        current = getattr(lane_state, kind) if lane_state is not None else None
        if current is None:
            state.continuations.discard((lane, kind))
            continue
        lane_baseline = baseline + (lane_offsets or {}).get(lane, 0.0)
        setattr(
            lane_state,
            kind,
            _Anchor(
                left + 3.0,
                lane_baseline,
                BBox(left + 3.0, lane_baseline - 20.0, 1.0, 40.0),
                current.event,
                continuation_start=True,
                onset=current.onset,
                tie_end=current.tie_end,
                key=current.key,
            ),
        )


def _finish_spanners(
    scene: PublicationScene,
    state: _OpenSpanners,
    right: float,
    staff_y: float,
    style: PublicationStyle,
    *,
    ending_at: Fraction | None = None,
) -> None:
    for lane, lane_state in state.lanes.items():
        for kind in ("tie", "slur", "slide", "trill"):
            current = getattr(lane_state, kind)
            if current is None:
                continue
            if (
                kind == "tie"
                and ending_at is not None
                and current.tie_end is not None
                and current.tie_end < ending_at
            ):
                lane_state.tie = None
                state.continuations.discard((lane, kind))
                continue
            end = _Anchor(
                right - 3,
                current.y,
                BBox(right - 3, current.y, 1, 1),
                current.event,
                key=current.key,
            )
            node = _spanner(
                kind,
                current,
                end,
                style=style,
                continuation=True,
                continuation_start=current.continuation_start
                and kind in {"tie", "slur"},
                row_top=state.row_tops.get(lane),
            )
            scene.add(node)
            _register_span_node(scene, node)
            state.continuations.add((lane, kind))


def _slide_above_reserve(style: PublicationStyle) -> float:
    return max(18.0, style.note_size * 0.55 + style.spanner_base_clearance)


def _tie_marks_at_endpoint(anchor: _Anchor, style: PublicationStyle) -> list[InkBox]:
    event = anchor.event
    if not (
        event.articulation or event.articulations or event.ornaments or event.technical
    ):
        return []
    return [
        InkBox(
            anchor.x + mark.ink_box.left,
            anchor.y + mark.ink_box.top,
            anchor.x + mark.ink_box.right,
            anchor.y + mark.ink_box.bottom,
        )
        for mark in mark_layouts(event, style, pitch_rows=anchor.pitch_rows)
    ]


def _spanner(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    style: PublicationStyle | None = None,
    continuation: bool = False,
    continuation_start: bool = False,
    chord_tone: tuple[int, int] | None = None,
    *,
    row_top: float | None = None,
) -> SceneNode:
    resolved_style = style or PublicationStyle()
    if (
        kind == "tie"
        and chord_tone is None
        and (start.event.is_chord or end.event.is_chord)
    ):
        first_rows = start.pitch_rows or pitch_layouts(start.event, resolved_style)
        last_rows = end.pitch_rows or pitch_layouts(end.event, resolved_style)
        children = [
            _spanner(
                kind,
                start,
                end,
                resolved_style,
                continuation,
                continuation_start,
                (first_index, last_index),
                row_top=row_top,
            )
            for first_index, first in enumerate(first_rows)
            for last_index, last in enumerate(last_rows)
            if _tie_pitch(first.pitch, start.key) == _tie_pitch(last.pitch, end.key)
        ]
        if children:
            boxes = [
                list(map(float, str(child.attrs["data-bbox"]).split()))
                for child in children
            ]
            x = min(box[0] for box in boxes)
            y = min(box[1] for box in boxes)
            right = max(box[0] + box[2] for box in boxes)
            bottom = max(box[1] + box[3] for box in boxes)
            source_ids = tuple(
                dict.fromkeys(
                    source_id
                    for child in children
                    for source_id in str(child.attrs.get("data-source-ids", "")).split()
                )
            )
            layout = SpanLayout(
                "tie",
                BBox(x, y, right - x, bottom - y),
                source_ids,
                "end" if continuation else "start" if continuation_start else "none",
            )
            return SceneNode(
                "g",
                {"class": "chord-ties", **_span_attrs(layout, role="tie")},
                children=children,
            )
    ink_width = _SPANNER_STROKE
    arc_bounds = None
    if kind == "trill":
        trill_mark = (
            next(
                (
                    mark
                    for mark in mark_layouts(start.event, resolved_style)
                    if mark.mark_id == "trill-mark"
                ),
                None,
            )
            if not continuation_start
            else None
        )
        if trill_mark is not None:
            sx = start.x + trill_mark.ink_box.right + 2.0
            base = start.y + (trill_mark.ink_box.top + trill_mark.ink_box.bottom) / 2
        else:
            sx = start.x + 4.0
            base = min(start.bbox.y, end.bbox.y) + resolved_style.annotation_size / 2
        ex = max(sx + 6.0, end.x - resolved_style.note_size * 0.35)
        mark_height = (
            trill_mark.ink_box.bottom - trill_mark.ink_box.top
            if trill_mark is not None
            else mark_graphic_box("trill-mark", resolved_style).height
        )
        tail_height = mark_height * 0.43
        d = trill_tail_path(sx, ex, base, tail_height)
        ink_width = 0.0
        trill_points = ((sx, base - tail_height / 2), (ex, base + tail_height / 2))
    elif kind == "slide":
        direction = start.event.slide_direction or "up"
        distance = max(0.0, end.x - start.x)
        inset = min(
            resolved_style.slide_endpoint_offset,
            max(4.0, distance * 0.20),
        )
        sx = start.x + inset
        ex = end.x - inset
        if ex <= sx + 4:
            sx = start.x + 2
            ex = max(sx + 4, end.x - 2)
        span = ex - sx
        base = min(start.bbox.y, end.bbox.y) - resolved_style.spanner_base_clearance
        sy = base + (2.0 if direction == "up" else -1.0)
        ey = base + (-2.0 if direction == "up" else 3.0)
        cx = (sx + ex) / 2
        cy = min(sy, ey) - max(6.0, min(14.0, span * 0.16))
        commands = [f"M {sx:g} {sy:g} Q {cx:g} {cy:g} {ex:g} {ey:g}"]
        slide_points = [(sx, sy), (cx, cy), (ex, ey)]
        if not continuation:
            tangent_x = ex - cx
            tangent_y = ey - cy
            tangent_length = max(0.001, math.hypot(tangent_x, tangent_y))
            ux = tangent_x / tangent_length
            uy = tangent_y / tangent_length
            head = 4.5
            wing = 2.5
            left = (
                ex - ux * head + uy * wing,
                ey - uy * head - ux * wing,
            )
            right = (
                ex - ux * head - uy * wing,
                ey - uy * head + ux * wing,
            )
            commands.append(
                f"M {left[0]:g} {left[1]:g} L {ex:g} {ey:g} L {right[0]:g} {right[1]:g}"
            )
            slide_points.extend((left, right))
        d = " ".join(commands)
    else:

        def endpoint_y(anchor: _Anchor, index: int | None) -> float:
            if index is None and kind == "tie":
                top = note_attachment_top(
                    anchor.event, resolved_style, pitch_rows=anchor.pitch_rows
                )
            elif index is None:
                top = (
                    anchor.attachment_top
                    if anchor.attachment_top is not None
                    else slur_attachment_top(
                        anchor.event, resolved_style, pitch_rows=anchor.pitch_rows
                    )
                )
            else:
                rows = anchor.pitch_rows or pitch_layouts(anchor.event, resolved_style)
                row = rows[index]
                top = min(
                    row.note_box.top,
                    min(
                        (dot.top for dot in row.octave_boxes), default=row.note_box.top
                    ),
                )
                if row.accidental_box is not None:
                    top = min(top, row.accidental_box.top)
            return anchor.y + top - resolved_style.note_size * 0.1

        if continuation and continuation_start:
            start_y = (
                row_top - resolved_style.note_size * 0.1
                if row_top is not None
                else endpoint_y(start, None)
            )
            end_y = start_y
        else:
            start_y = (
                0.0
                if continuation_start
                else endpoint_y(start, chord_tone[0] if chord_tone else None)
            )
            end_y = (
                0.0
                if continuation
                else endpoint_y(end, chord_tone[1] if chord_tone else None)
            )
        start_inset = (
            0.0
            if continuation_start
            else arc_endpoint_inset(start.event, resolved_style)
        )
        end_inset = (
            0.0 if continuation else arc_endpoint_inset(end.event, resolved_style)
        )
        if kind == "tie":
            highest_endpoint = (
                start_y
                if continuation
                else end_y
                if continuation_start
                else min(start_y, end_y)
            )
            band_top = highest_endpoint - resolved_style.note_size * TIE_BOW_RISE_RATIO
            gap = resolved_style.note_size * 0.035
            start_marks = (
                []
                if continuation_start
                else _tie_marks_at_endpoint(start, resolved_style)
            )
            end_marks = (
                [] if continuation else _tie_marks_at_endpoint(end, resolved_style)
            )
            left = start.x + start_inset
            right = end.x - end_inset
            safe_left = max(
                (
                    box.right + gap
                    for box in start_marks
                    if box.top <= start_y + gap and box.bottom >= band_top - gap
                ),
                default=left,
            )
            safe_right = min(
                (
                    box.left - gap
                    for box in end_marks
                    if box.top <= end_y + gap and box.bottom >= band_top - gap
                ),
                default=right,
            )
            safe_left, safe_right = max(left, safe_left), min(right, safe_right)
            minimum_span = min(right - left, resolved_style.note_size * 0.40)
            if safe_right - safe_left >= minimum_span:
                start_inset, end_inset = safe_left - start.x, end.x - safe_right
            else:
                # If the remaining opening is too narrow, pass above the stack
                # of marks instead of shrinking the tie to a tiny fragment.
                clear_y = min(
                    (
                        box.top - gap
                        for boxes, endpoint in (
                            (start_marks, start_y),
                            (end_marks, end_y),
                        )
                        for box in boxes
                        if box.top <= endpoint + gap
                        and box.left < right
                        and box.right > left
                    ),
                    default=highest_endpoint,
                )
                start_y = min(start_y, clear_y)
                end_y = min(end_y, clear_y)
        d, arc_bounds = note_arc(
            start.x + start_inset,
            start_y,
            end.x - end_inset,
            end_y,
            resolved_style.note_size,
            from_previous_row=continuation_start,
            to_next_row=continuation,
            bow=kind == "tie",
        )
    source_ids = list(
        dict.fromkeys(
            [
                *start.event.source_roles.get(f"{kind}_start", []),
                *end.event.source_roles.get(f"{kind}_stop", []),
            ]
        )
    )
    if arc_bounds is not None:
        layout = SpanLayout(
            kind,
            arc_bounds,
            tuple(source_ids),
            "end" if continuation else "start" if continuation_start else "none",
        )
    else:
        layout = _spanner_layout(
            kind,
            start,
            end,
            continuation=continuation,
            continuation_start=continuation_start,
            ink_width=ink_width,
            path_points=trill_points if kind == "trill" else tuple(slide_points),
            source_ids=tuple(source_ids),
        )
    attrs: dict[str, str | float | int] = {
        "class": "trill-wavy" if kind == "trill" else kind,
        "d": d,
        **_span_attrs(layout, role=kind),
    }
    if kind == "slide":
        attrs["stroke-width"] = ink_width
    if continuation:
        attrs["data-continuation"] = "end"
    elif continuation_start:
        attrs["data-continuation"] = "start"
    return SceneNode("path", attrs)


def _spanner_layout(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    *,
    continuation: bool,
    continuation_start: bool,
    ink_width: float,
    path_points: tuple[tuple[float, float], ...],
    source_ids: tuple[str, ...],
) -> SpanLayout:
    stroke = ink_width
    xs = [point[0] for point in path_points]
    ys = [point[1] for point in path_points]
    return SpanLayout(
        kind,
        BBox(
            min(xs) - stroke / 2,
            min(ys) - stroke / 2,
            max(xs) - min(xs) + stroke,
            max(ys) - min(ys) + stroke,
        ),
        source_ids,
        "end" if continuation else "start" if continuation_start else "none",
    )
