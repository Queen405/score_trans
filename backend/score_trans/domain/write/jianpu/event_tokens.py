"""生成单音、和弦、倚音与连音组的简谱 token。"""

from __future__ import annotations
from .pitch_links import (
    _CONTINUOUS_SLIDE_TOKEN,
    _prefix_marks,
    _tuplet_prefixes,
    _join_prefixes,
)
from .pitch_body import _grace_mark_tokens, _pitch_body, _fraction_token
from .tuplet_weights import _tuplet_weights, _integer_weights
from ...notation.range_marks import commands_at, written_event

import re
from dataclasses import dataclass
from fractions import Fraction

from ....models.common.types import AccidentalMode
from ....models.score import Event, Measure
from ...notation.jianpu_tokens import (
    DURATION_PREFIXES,
    duration_affixes,
    tuplet_normal_notes,
)


def _events_to_tokens(
    measure: Measure,
    events: list[Event],
    *,
    accidental_mode: AccidentalMode,
    lane: int = 1,
) -> list[str]:
    events = [written_event(event) for event in events]
    tokens: list[str] = []
    slots: dict[Fraction, int] = {}
    cursor = Fraction()
    full_rest = _full_measure_rest(events, measure)
    index = 0
    while index < len(events):
        event = events[index]
        slots[cursor] = len(tokens)
        cursor += event.duration
        if _hidden_rest(event):
            if event is full_rest:
                tokens.append(_event_to_token(event, full_measure_rest=True))
            index += 1
            continue
        if event.tuplet_start and event.tuplet_count:
            group = _collect_tuplet_events(events, index)
            if _is_complete_tuplet(group):
                tokens.append(_tuplet_to_token(group, accidental_mode=accidental_mode))
                cursor += sum(e.duration for e in group[1:])
                index += len(group)
                continue
        _emit_note(tokens, event, accidental_mode, full_rest)
        index += 1
    slots[cursor] = len(tokens)
    for pos, marks in sorted(commands_at(measure, lane, slots).items(), reverse=True):
        tokens[pos:pos] = marks
    return tokens


def _event_prefix_tokens(event: Event, accidental_mode: AccidentalMode) -> list[str]:
    tokens: list[str] = []
    if event.dynamic:
        tokens.append(f"\\{event.dynamic}")
    tokens.extend(_grace_mark_tokens(event, accidental_mode))
    if event.trill_start:
        tokens.append("^rl")
    if event.trill_stop:
        tokens.append("^re")
    _prefix_marks(event, tokens)
    if event.slide_stop:
        tokens.append(f"^{_CONTINUOUS_SLIDE_TOKEN}")
    return tokens


def _event_to_token(
    event: Event,
    *,
    accidental_mode: AccidentalMode = "auto",
    full_measure_rest: bool = False,
) -> str:
    if full_measure_rest:
        return "w0"
    body = _pitch_body(event, accidental_mode)
    try:
        prefix, suffix = duration_affixes(
            event.duration, allow_whole=event.kind != "rest"
        )
    except ValueError:
        if event.duration <= 0:
            raise
        return _fraction_token(event, body)
    body = prefix + body + suffix
    if event.tie_stop:
        body = "~" + body
    if event.slur_start:
        body = "(" + body
    if event.slur_stop:
        body = body + ")"
    if event.tie_start:
        body = body + "~"
    return body


def _full_measure_rest(events: list[Event], measure: Measure) -> Event | None:
    if len(events) != 1:
        return None
    event = events[0]
    if (
        event.kind == "rest"
        and event.measure_rest
        and not event.start
        and event.duration == measure.duration
        and event.tuplet_id is None
        and not event.tuplet_start
    ):
        return event
    return None


def _collect_tuplet_events(events: list[Event], start_index: int) -> list[Event]:
    first = events[start_index]
    group = [first]
    tuplet_id = first.tuplet_id
    declared_count = max(1, first.tuplet_count or 1)
    for event in events[start_index + 1 :]:
        if tuplet_id is None:
            if len(group) >= declared_count:
                break
            if event.tuplet_id is not None or event.tuplet_start:
                break
        elif event.tuplet_id != tuplet_id:
            break
        group.append(event)
        if event.tuplet_stop:
            break
    return group


def _is_complete_tuplet(events: list[Event]) -> bool:
    if len(events) < 2:
        return False
    first = events[0]
    if first.tuplet_id is None:
        # An in-memory group without span IDs can declare its member count on
        # the first event. Collection stops at that count or a new group.
        return len(events) == first.tuplet_count or events[-1].tuplet_stop
    return events[-1].tuplet_stop and all(
        (event.tuplet_count, event.tuplet_normal_count)
        == (first.tuplet_count, first.tuplet_normal_count)
        for event in events
    )


@dataclass(slots=True)
class _TupletEmission:
    length_prefix: str
    bodies: list[str]
    external_start: int | None
    external_stop: int | None


def _tuplet_emission_plan(
    events: list[Event],
    *,
    accidental_mode: AccidentalMode = "auto",
) -> _TupletEmission:
    actual_count = events[0].tuplet_count or len(events)
    normal_count = events[0].tuplet_normal_count or tuplet_normal_notes(actual_count)
    total = sum((event.duration for event in events), Fraction(0))
    weights = _tuplet_weights(events, total, actual_count, normal_count)
    length_prefix = next(
        (prefix for prefix, value in DURATION_PREFIXES.items() if value == total),
        "" if total == 1 else f"{total.numerator}/{total.denominator}",
    )
    weights = _integer_weights(events, weights)
    external_start = 0 if events[0].slur_start else None
    external_stop = len(events) - 1 if events[-1].slur_stop else None
    bodies = [
        _event_to_tuplet_body(
            event,
            accidental_mode=accidental_mode,
            weight=weight,
            include_slur_start=index != external_start,
            include_slur_stop=index != external_stop,
        )
        for index, (event, weight) in enumerate(zip(events, weights, strict=True))
    ]
    return _TupletEmission(
        length_prefix=length_prefix,
        bodies=bodies,
        external_start=external_start,
        external_stop=external_stop,
    )


def _tuplet_to_token(
    events: list[Event],
    *,
    accidental_mode: AccidentalMode = "auto",
) -> str:
    plan = _tuplet_emission_plan(events, accidental_mode=accidental_mode)
    if all(re.fullmatch(r"[0-7][',]*", body) for body in plan.bodies):
        body = "".join(plan.bodies)
    else:
        body = " ".join(plan.bodies)
    prefix = "(" if plan.external_start is not None else ""
    suffix = ")" if plan.external_stop is not None else ""
    return f"{prefix}{plan.length_prefix}${body}${suffix}"


def _event_to_tuplet_body(
    event: Event,
    *,
    accidental_mode: AccidentalMode = "auto",
    weight: Fraction,
    include_slur_start: bool = True,
    include_slur_stop: bool = True,
) -> str:
    body = _pitch_body(event, accidental_mode)
    if weight != 1:
        duration_prefix, duration_suffix = duration_affixes(
            weight, allow_whole=event.kind != "rest"
        )
        body = duration_prefix + body + duration_suffix
    if event.tie_stop:
        body = "~" + body
    if event.slur_start and include_slur_start:
        body = "(" + body
    if event.slur_stop and include_slur_stop:
        body = body + ")"
    if event.tie_start:
        body = body + "~"
    prefixes = _tuplet_prefixes(event)
    # 连音组按最长记号匹配。震音 ^l 和权重 h 必须分开，否则会读成连线滑音 ^lh。
    body = _join_prefixes(prefixes, body)
    return " ".join([*_grace_mark_tokens(event, accidental_mode), body])


def _hidden_rest(event: Event) -> bool:
    return event.kind == "rest" and event.hidden and event.tuplet_id is None


def _emit_note(
    tokens: list[str],
    event: Event,
    accidental_mode: AccidentalMode,
    full_rest: Event | None,
) -> None:
    tokens.extend(_event_prefix_tokens(event, accidental_mode))
    tokens.append(
        _event_to_token(
            event,
            accidental_mode=accidental_mode,
            full_measure_rest=event is full_rest,
        )
    )
