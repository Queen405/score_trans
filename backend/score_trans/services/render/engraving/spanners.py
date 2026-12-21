"""为跨小节和跨行的连线配对。弧线的几何与起止来源分别保留。"""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from ....domain.notation.pitch_spelling import jianpu_pitch_to_written
from ....domain.score.voices import LaneKey
from ....models.score import JianpuPitch
from .layout_types import SpanLayout, _Anchor, _OpenSlur, _OpenSpanners
from .pitch_layout import pitch_layouts
from .scene import BBox, PublicationScene, SceneNode
from .slurs import _finish_slurs, route_voice_slurs
from .span_arcs import slur_path, tie_path
from .span_paths import slide_path, trill_path
from .span_sources import _register_span_node, _span_attrs, _span_node
from .style import PublicationStyle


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
    style: PublicationStyle,
    *,
    lane: LaneKey = (None, "1"),
) -> None:
    event = anchor.event
    lane_state = state.lane(lane)
    if (lane, "tie") in state.continuations:
        state.row_tops[lane] = min(
            min((box.y for box in anchor.notation_boxes), default=anchor.bbox.y),
            state.row_tops.get(lane, math.inf),
        )
    for kind in ("tie", "slide", "trill"):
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
            _place_span(scene, node, lane_state.slurs)
            setattr(state.lane(source_lane), kind, None)
            state.continuations.discard((source_lane, kind))
        if start:
            setattr(lane_state, kind, anchor)

    route_voice_slurs(scene, state, lane_state.slurs, anchor, style)


def _place_span(
    scene: PublicationScene, node: SceneNode, slurs: list[_OpenSlur]
) -> None:
    scene.add(node)
    _register_span_node(scene, node)
    if slurs and node.attrs.get("data-span-kind") == "tie":
        slurs[-1].obstacles.append(
            BBox(*map(float, str(node.attrs["data-bbox"]).split()))
        )


def _start_spanner_continuations(
    state: _OpenSpanners,
    left: float,
    baseline: float,
    *,
    lane_offsets: dict[LaneKey, float] | None = None,
    slur_left: float,
) -> None:
    state.row_tops.clear()
    for lane, pending in state.lanes.items():
        for slur in pending.slurs:
            y = baseline + (lane_offsets or {}).get(lane, 0.0)
            slur.start = _Anchor(
                slur_left,
                y,
                BBox(slur_left, y, 1, 1),
                slur.start.event,
                continuation_start=True,
            )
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
        for kind in ("tie", "slide", "trill"):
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
                continuation_start=current.continuation_start and kind == "tie",
                row_top=state.row_tops.get(lane),
            )
            _place_span(scene, node, lane_state.slurs)
            state.continuations.add((lane, kind))
        _finish_slurs(scene, lane_state.slurs, right, style)


def _slide_above_reserve(style: PublicationStyle) -> float:
    return max(18.0, style.note_size * 0.55 + style.spanner_base_clearance)


def _chord_ties(
    children: list[SceneNode], continuation: bool, continuation_start: bool
) -> SceneNode:
    boxes = [
        list(map(float, str(child.attrs["data-bbox"]).split())) for child in children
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
            return _chord_ties(children, continuation, continuation_start)
    if kind == "trill":
        d, bounds = trill_path(start, end, resolved_style, continuation_start)
    elif kind == "slide":
        d, bounds = slide_path(start, end, resolved_style, continuation)
    elif kind == "slur":
        d, bounds = slur_path(start, end, resolved_style, continuation, [])
    else:
        d, bounds = tie_path(
            (start, end),
            resolved_style,
            continuation=continuation,
            chord_tone=chord_tone,
            row_top=row_top,
        )
    return _span_node(kind, start, end, (d, bounds), (continuation, continuation_start))
