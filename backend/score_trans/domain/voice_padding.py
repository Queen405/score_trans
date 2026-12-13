"""补齐独立声线的空拍，保留原始起拍和连音组。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..models.score import Event, Measure
from .jianpu_tokens import duration_affixes


def _visible_events(
    timed: list[tuple[Fraction, Event]], duration: Fraction, beat: Fraction
) -> list[tuple[Fraction, Event]]:
    sounding = any(e.pitches for _, e in timed)
    result = []
    for start, event in timed:
        if event.kind != "rest" or event.tuplet_id:
            result.append((start, event))
            continue
        # 隐藏休止占据的间隙由下一音的绝对起拍或小节结束时间补齐。
        if event.hidden:
            continue
        if not start and event.duration >= duration:
            if sounding:
                continue
            event = replace(
                event,
                duration=min(event.duration, beat),
                dotted=0,
                measure_rest=False,
            )
        result.append((start, event))
    return result


def _visible_rests(start: Fraction, end: Fraction, beat: Fraction) -> list[Event]:
    rests: list[Event] = []
    while start < end:
        stop = min(end, (start // beat + 1) * beat)
        rests.append(
            Event(kind="rest", duration=stop - start, start=start, generated=True)
        )
        start = stop
    return rests


def _mergeable_rest(event: Event) -> bool:
    return (
        event.kind == "rest"
        and event.duration > 0
        and not any(
            (
                event.hidden,
                event.measure_rest,
                event.tuplet_id,
                event.tuplet_count,
                event.tuplet_start,
                event.tuplet_stop,
                event.tuplet_spans,
                event.beams,
                event.dynamic,
                event.articulation,
                event.articulations,
                event.ornaments,
                event.technical,
                event.grace_before,
                event.grace_after,
                event.lyric,
                event.lyrics,
                event.tie_start,
                event.tie_stop,
                event.slur_start,
                event.slur_stop,
                event.slide_start,
                event.slide_stop,
                event.trill_start,
                event.trill_stop,
            )
        )
    )


def _has_text_between(start: Fraction, end: Fraction, points: set[Fraction]) -> bool:
    return any(start < point < end for point in points)


def _rest_span(
    events: list[Event], index: int, text_starts: set[Fraction]
) -> tuple[int, Fraction, int]:
    first = events[index]
    start = first.start or Fraction(0)
    end = start + first.duration
    best_stop = index + 1
    duration = first.duration
    dots = first.dotted
    if not _mergeable_rest(first):
        return best_stop, duration, dots
    for following in range(index + 1, len(events)):
        event = events[following]
        if not _mergeable_rest(event) or event.start != end:
            break
        end += event.duration
        total = end - start
        # Two or more quarters need multiple printed zeros.
        if total >= 2 or _has_text_between(start, end, text_starts):
            break
        try:
            _, suffix = duration_affixes(total, allow_whole=False)
        except ValueError:
            continue
        if "-" not in suffix:
            best_stop = following + 1
            duration = total
            dots = len(suffix)
    return best_stop, duration, dots


def _compact_rests(events: list[Event], text_starts: set[Fraction]) -> list[Event]:
    """Prefer the longest consecutive rest that prints as a single zero."""
    result: list[Event] = []
    index = 0
    while index < len(events):
        first = events[index]
        best_stop, duration, dots = _rest_span(events, index, text_starts)
        if best_stop > index + 1:
            first = _merge_rests(events[index:best_stop], duration, dots)
        result.append(first)
        index = best_stop
    return result


def fill_voice_measure(
    measure: Measure,
    timed: list[tuple[Fraction, Event]],
    span: Fraction,
    voice: str,
    staff: str | None,
) -> Measure:
    beat = Fraction(4, measure.beat_type)
    span = max(span, beat * measure.beats_per_measure)
    timed = _visible_events(timed, measure.duration, beat)
    events: list[Event] = []
    cursor = Fraction(0)
    for start, event in sorted(timed, key=lambda item: item[0]):
        events.extend(_visible_rests(cursor, start, beat))
        events.append(replace(event, start=start))
        cursor = max(cursor, start + event.duration)
    events.extend(_visible_rests(cursor, span, beat))
    events = _compact_rests(
        events,
        {block.start for block in measure.text_blocks if block.start is not None},
    )
    for event in events:
        event.voice = voice
        event.staff = staff

    beats = [replace(item, events=[]) for item in measure.beats]
    if beats:
        for event in events:
            index = min(len(beats) - 1, max(0, (event.start or Fraction(0)) // beat))
            beats[index].events.append(event)
    return replace(measure, duration=span, events=events, beats=beats)


def _merge_rests(events: list[Event], duration: Fraction, dots: int) -> Event:
    source_ids: dict[str, None] = {}
    source_roles: dict[str, dict[str, None]] = {}
    for event in events:
        source_ids.update(dict.fromkeys(event.source_ids))
        for role, ids in event.source_roles.items():
            source_roles.setdefault(role, {}).update(dict.fromkeys(ids))
    return replace(
        events[0],
        duration=duration,
        dotted=dots,
        source_token=None,
        source_ids=list(source_ids),
        source_roles={role: list(ids) for role, ids in source_roles.items()},
    )
