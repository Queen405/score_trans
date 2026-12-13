"""声线补齐与休止符的时值处理。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..models.score import Event, Measure
from .jianpu_tokens import duration_affixes
from .provenance import merged_event_sources


def _visible_rests(start: Fraction, end: Fraction, beat: Fraction) -> list[Event]:
    rests: list[Event] = []
    while start < end:
        stop = min(end, (start // beat + 1) * beat)
        rests.append(Event(kind="rest", duration=stop - start, start=start))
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


def _single_zero_run(
    events: list[Event], index: int, text_starts: set[Fraction]
) -> tuple[int, Fraction, int]:
    """Find the longest rest drawable as one zero without swallowing a text anchor."""
    first = events[index]
    best = (index + 1, first.duration, first.dotted)
    if not _mergeable_rest(first):
        return best
    start = first.start or Fraction(0)
    end = start + first.duration
    for following in range(index + 1, len(events)):
        event = events[following]
        if not _mergeable_rest(event) or event.start != end:
            break
        end += event.duration
        total = end - start
        if total >= 2 or any(start < point < end for point in text_starts):
            break
        dots = _single_zero_dots(total)
        if dots is not None:
            best = (following + 1, total, dots)
    return best


def _compact_rests(events: list[Event], text_starts: set[Fraction]) -> list[Event]:
    result: list[Event] = []
    index = 0
    while index < len(events):
        first = events[index]
        best_stop, duration, dots = _single_zero_run(events, index, text_starts)
        if best_stop > index + 1:
            source_ids, source_roles = merged_event_sources(events[index:best_stop])
            first = replace(
                first,
                duration=duration,
                dotted=dots,
                source_token=None,
                source_ids=source_ids,
                source_roles=source_roles,
            )
        result.append(first)
        index = best_stop
    return result


def fill_voice_events(
    measure: Measure,
    timed: list[tuple[Fraction, Event]],
    span: Fraction,
    *,
    keep_measure_rests: bool,
) -> list[Event]:
    """Keep a full silent bar intact for engraving. Text emission uses explicit rests."""
    if keep_measure_rests and not timed and span > 0:
        return [Event("rest", span, start=Fraction(0), measure_rest=True)]
    beat = Fraction(4, measure.beat_type)
    if len(timed) == 1:
        start, event = timed[0]
        if _whole_visible_rest(event, start, measure.duration):
            if keep_measure_rests and event.duration == span:
                return [replace(event, start=start, measure_rest=True)]
            timed = [(start, _first_beat_rest(event, beat))]
    events: list[Event] = []
    cursor = Fraction(0)
    for start, event in sorted(timed, key=lambda item: item[0]):
        events.extend(_visible_rests(cursor, start, beat))
        events.append(replace(event, start=start))
        cursor = max(cursor, start + event.duration)
    events.extend(_visible_rests(cursor, span, beat))
    return _compact_rests(
        events,
        {block.start for block in measure.text_blocks if block.start is not None},
    )


def _whole_visible_rest(event: Event, start: Fraction, duration: Fraction) -> bool:
    return (
        start == 0
        and event.kind == "rest"
        and not event.hidden
        and not event.tuplet_id
        and event.duration >= duration
    )


def _first_beat_rest(event: Event, beat: Fraction) -> Event:
    """Preserve the original rest's marks only on the first beat of written text."""
    return replace(
        event, duration=min(event.duration, beat), dotted=0, measure_rest=False
    )


def _single_zero_dots(duration: Fraction) -> int | None:
    try:
        _, suffix = duration_affixes(duration, allow_whole=False)
    except ValueError:
        return None
    return None if "-" in suffix else len(suffix)
