from __future__ import annotations
from collections.abc import Iterable
from ...models.score import Event, JianpuScore


def _score_source_ids(score: JianpuScore) -> set[str]:
    return _event_source_ids(
        event for measure in score.measures for event in measure.events
    )


def _event_source_ids(events: Iterable[Event]) -> set[str]:
    return {
        source_id
        for event in events
        for source_id in [
            *event.source_ids,
            *(pitch.source_id for pitch in event.pitches),
        ]
        if source_id
    }
