"""生成单音、和弦、倚音与连音组的简谱 token。"""

from __future__ import annotations
from ...notation.range_marks import commands_at, written_event

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

from ....models.common.types import AccidentalMode
from ....models.score import Event, Measure
from ...notation.accidentals import pitch_to_token
from ...notation.jianpu_tokens import (
    DURATION_PREFIXES,
    duration_affixes,
    tuplet_normal_notes,
)
from ...notation.mark_catalog import PERFORMANCE_MARKS
from ...notation.performance_marks import event_mark_ids, mark_token

_CONTINUOUS_SLIDE_TOKEN = mark_token("continuous-slide") or "lh"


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
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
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
        tokens.extend(_event_prefix_tokens(event, accidental_mode))
        tokens.append(
            _event_to_token(
                event,
                accidental_mode=accidental_mode,
                full_measure_rest=event is full_rest,
            )
        )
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
    articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    for mark in event_mark_ids(
        articulations,
        list(event.ornaments),
        list(event.technical),
    ):
        if mark == "trill-mark" and event.trill_start:
            continue
        token = mark_token(mark)
        if token:
            tokens.append(f"^{token}")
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
    if event.kind == "rest":
        body = "0"
    else:
        tokens = [
            pitch_to_token(pitch, accidental_mode=accidental_mode)
            for pitch in event.pitches
        ]
        body = (
            "[" + "+".join(tokens) + "]"
            if len(tokens) > 1
            else tokens[0]
            if tokens
            else "0"
        )
    try:
        prefix, suffix = duration_affixes(
            event.duration, allow_whole=event.kind != "rest"
        )
    except ValueError:
        if event.duration <= 0:
            raise
        tie_in = "~" if event.tie_stop else ""
        tie_out = "~" if event.tie_start else ""
        slur_in = "(" if event.slur_start else ""
        slur_out = ")" if event.slur_stop else ""
        length = f"{event.duration.numerator}/{event.duration.denominator}"
        return f"{slur_in}{length}${tie_in}{body}{tie_out}${slur_out}"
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


def _can_write_weight(event: Event, weight: Fraction) -> bool:
    try:
        duration_affixes(weight, allow_whole=event.kind != "rest")
    except ValueError:
        return False
    return True


def _tuplet_emission_plan(
    events: list[Event],
    *,
    accidental_mode: AccidentalMode = "auto",
) -> _TupletEmission:
    actual_count = events[0].tuplet_count or len(events)
    normal_count = events[0].tuplet_normal_count or tuplet_normal_notes(actual_count)
    total = sum((event.duration for event in events), Fraction(0))
    equal_default = (
        len(events) == actual_count
        and normal_count == tuplet_normal_notes(actual_count)
        and all(event.duration == total / actual_count for event in events)
    )
    weights = [
        Fraction(1)
        if equal_default
        else event.duration * Fraction(actual_count, normal_count)
        for event in events
    ]
    length_prefix = next(
        (prefix for prefix, value in DURATION_PREFIXES.items() if value == total),
        "" if total == 1 else f"{total.numerator}/{total.denominator}",
    )
    if any(
        not _can_write_weight(event, weight)
        for event, weight in zip(events, weights, strict=True)
    ):
        denominator = lcm(*(weight.denominator for weight in weights))
        integers = [int(weight * denominator) for weight in weights]
        common = gcd(*integers)
        weights = [Fraction(weight // common) for weight in integers]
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


def _grace_mark_tokens(event: Event, accidental_mode: AccidentalMode) -> list[str]:
    tokens = []
    for position, pitches in (("q", event.grace_before), ("h", event.grace_after)):
        if pitches:
            grace_tokens = ",".join(
                pitch_to_token(pitch, accidental_mode=accidental_mode)
                for pitch in pitches
            )
            tokens.append(f"^{position}{{{grace_tokens}}}")
    return tokens


def _event_to_tuplet_body(
    event: Event,
    *,
    accidental_mode: AccidentalMode = "auto",
    weight: Fraction,
    include_slur_start: bool = True,
    include_slur_stop: bool = True,
) -> str:
    if event.kind == "rest":
        body = "0"
    else:
        tokens = [
            pitch_to_token(pitch, accidental_mode=accidental_mode)
            for pitch in event.pitches
        ]
        body = (
            "[" + "+".join(tokens) + "]"
            if len(tokens) > 1
            else tokens[0]
            if tokens
            else "0"
        )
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
    prefixes: list[str] = []
    if event.dynamic:
        prefixes.append(f"\\{event.dynamic}")
    all_marks = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    for mark in event_mark_ids(
        all_marks,
        list(event.ornaments),
        list(event.technical),
    ):
        token = mark_token(mark)
        if token:
            prefixes.append(f"^{token}")
    if event.slide_stop:
        prefixes.append(f"^{_CONTINUOUS_SLIDE_TOKEN}")
    # 连音组按最长记号匹配。震音 ^l 和权重 h 必须分开，否则会读成连线滑音 ^lh。
    separator = ""
    if prefixes and prefixes[-1].startswith("^"):
        last = prefixes[-1][1:]
        combined = last + body
        if any(
            len(mark.token) > len(last) and combined.startswith(mark.token)
            for mark in PERFORMANCE_MARKS
        ):
            separator = " "
    body = separator.join([*prefixes, body])
    return " ".join([*_grace_mark_tokens(event, accidental_mode), body])
