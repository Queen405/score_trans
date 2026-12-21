"""声线分组及相对谱表基线的垂直偏移。"""

from __future__ import annotations

from dataclasses import replace

from ....domain.score.voices import (
    LaneKey,
    events_are_polyphonic,
    group_event_lanes,
    lane_key,
)
from ....models.score import (
    Event,
    Measure,
)


def _measure_render_lanes(visual_events: list[Event]) -> list[list[Event]] | None:
    """真复调小节按声线分组视觉事件（含 extension 槽位），否则返回 None。

    仅在同一 staff 上不同 voice 时间重叠时拆分；分组顺序与
    ``group_event_lanes`` 一致（voice 数字升序、staff 次之）。
    """
    # Extension slots still occupy musical time. Include them in overlap
    # detection; otherwise a later entry loses the sustained voice beside it.
    occupancy = [
        replace(event, kind="rest") if event.kind == "extension" else event
        for event in visual_events
    ]
    if not events_are_polyphonic(occupancy):
        return None
    lanes = group_event_lanes(occupancy)
    if len(lanes) < 2:
        return None
    grouped: dict[LaneKey, list[Event]] = {key: [] for key, _events in lanes}
    for event in visual_events:
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
            continue
        key = lane_key(event)
        if key in grouped:
            grouped[key].append(event)
    return [grouped[key] for key, _events in lanes]


def _lane_probe(measure: Measure, events: list[Event]) -> Measure:
    return Measure(
        source_number=measure.source_number,
        duration=measure.duration,
        events=events,
        beats_per_measure=measure.beats_per_measure,
        beat_type=measure.beat_type,
    )
