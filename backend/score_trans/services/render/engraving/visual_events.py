"""将长音及休止拆为可见片段，原始事件的时值与来源保持不变。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ....domain.jianpu_tokens import is_notatable_duration
from ....models.score import (
    Event,
    Measure,
)
from .geometry import (
    _is_dotted_quarter_rest,
)
from .style import PublicationStyle


def _multi_rest_axis(style: PublicationStyle) -> float:
    return style.event_baseline - style.note_size * 0.32


def _event_token(event: Event) -> str:
    if event.kind == "rest" or not event.pitches:
        return "0"
    values = [str(pitch.degree) for pitch in event.pitches]
    return values[0] if len(values) == 1 else "[" + "+".join(values) + "]"


def _visual_events(measure: Measure) -> list[Event]:
    events = [
        e
        for e in measure.events
        if not (e.kind == "rest" and e.hidden and e.tuplet_id is None)
    ]
    if len(events) == 1:
        event = events[0]
        if (
            event.generated
            and event.kind == "rest"
            and event.duration >= measure.duration
        ):
            beat = Fraction(4, max(1, measure.beat_type))
            count = max(1, int(measure.duration / beat))
            return [
                replace(
                    event,
                    duration=beat,
                    start=beat * index,
                    source_ids=list(event.source_ids) if index == 0 else [],
                    source_roles=dict(event.source_roles) if index == 0 else {},
                )
                for index in range(count)
            ]
    resolved: list[Event] = []
    cursor = Fraction(0)
    for event in events:
        start = event.start if event.start is not None else cursor
        resolved.append(
            event if event.start is not None else replace(event, start=start)
        )
        cursor = start + event.duration
    return [piece for event in resolved for piece in _split_visual_event(event)]


def _split_visual_event(event: Event) -> list[Event]:
    if event.kind == "rest":
        return _split_long_rest(event)
    return _split_long_note(event)


def _split_long_note(event: Event) -> list[Event]:
    """Render a multi-beat note as beat slots (``1 - - -``), mirroring ``0 0 0 0``."""

    if (
        event.kind != "note"
        or not event.pitches
        or event.duration <= 1
        or event.tuplet_id
        or event.tuplet_count
        or event.tuplet_spans
    ):
        return [event]
    whole = int(event.duration)
    pieces: list[Fraction] = [Fraction(1)] * whole
    remainder = event.duration - whole
    note_dotted = event.dotted if remainder > 0 else 0
    if remainder > 0 and note_dotted == 0:
        pieces.append(remainder)
    result: list[Event] = []
    cursor = event.start
    for index, piece in enumerate(pieces):
        if index == 0:
            result.append(
                replace(event, duration=piece, dotted=note_dotted, start=cursor)
            )
        else:
            result.append(
                Event(
                    kind="extension",
                    duration=piece,
                    start=cursor,
                    voice=event.voice,
                    staff=event.staff,
                    source_token="-",
                )
            )
        if cursor is not None:
            cursor += piece
    return result


def _split_long_rest(event: Event) -> list[Event]:
    """Render a multi-beat rest as repeated quarter rests (0 0 0, not 0 - -)."""

    if (
        event.kind != "rest"
        or event.duration <= 1
        or _is_dotted_quarter_rest(event)
        or event.tuplet_id
        or event.tuplet_count
        or event.tuplet_spans
    ):
        return [event]
    whole = int(event.duration)
    pieces: list[Fraction] = [Fraction(1)] * whole
    remainder = event.duration - whole
    if remainder > 0:
        pieces.append(remainder)
    result: list[Event] = []
    cursor = event.start
    for index, piece in enumerate(pieces):
        if index == 0:
            result.append(replace(event, duration=piece, dotted=0, start=cursor))
        else:
            result.append(
                Event(
                    kind="rest",
                    duration=piece,
                    dotted=_rest_piece_dots(piece),
                    start=cursor,
                    voice=event.voice,
                    staff=event.staff,
                    generated=event.generated,
                    measure_rest=event.measure_rest,
                )
            )
        if cursor is not None:
            cursor += piece
    return result


def _rest_piece_dots(duration: Fraction) -> int:
    for dots in range(1, 4):
        base = duration / (2 - Fraction(1, 2**dots))
        if 0 < base < 1 and is_notatable_duration(base):
            return dots
    return 0
