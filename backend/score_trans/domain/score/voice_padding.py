"""补齐独立声线的空拍，保留原始起拍和连音组。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ...models.score import Event, Measure
from ..notation.jianpu_tokens import duration_affixes
from ..sources.provenance import merged_event_sources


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
    lane: tuple[str | None, str],
    *,
    keep_measure_rests: bool,
) -> Measure:
    staff, voice = lane
    beat = Fraction(4, measure.beat_type)
    if not keep_measure_rests and not measure.implicit:
        span = max(span, beat * measure.beats_per_measure)
    events = _filled_events(measure, timed, span, keep_measure_rests)
    for event in events:
        event.voice = voice
        event.staff = staff

    beats = [replace(item, events=[]) for item in measure.beats]
    if beats:
        for event in events:
            index = min(len(beats) - 1, max(0, (event.start or Fraction(0)) // beat))
            beats[index].events.append(event)
    return replace(measure, duration=span, events=events, beats=beats)


def _hidden_measure_rest(
    timed: list[tuple[Fraction, Event]], span: Fraction
) -> Event | None:
    if len(timed) != 1:
        return None
    start, event = timed[0]
    if start == 0 and event.hidden and event.measure_rest and event.duration == span:
        return replace(event, start=start)
    return None


def _filled_events(
    measure: Measure,
    timed: list[tuple[Fraction, Event]],
    span: Fraction,
    keep_measure_rests: bool,
) -> list[Event]:
    hidden = _hidden_measure_rest(timed, span)
    if hidden is not None:
        return [hidden]
    beat = Fraction(4, measure.beat_type)
    if keep_measure_rests and span > 0:
        rest = _full_bar_rest(timed, span)
        if rest is not None:
            return [rest]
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
    return events


def _merge_rests(events: list[Event], duration: Fraction, dots: int) -> Event:
    source_ids, source_roles = merged_event_sources(events)
    return replace(
        events[0],
        duration=duration,
        dotted=dots,
        source_token=None,
        source_ids=source_ids,
        source_roles=source_roles,
    )


def _full_bar_rest(timed: list[tuple[Fraction, Event]], span: Fraction) -> Event | None:
    """排版保留整小节休止，由视觉层按拍子展开或绘制多小节休止。"""
    if not timed:
        return Event("rest", span, start=Fraction(), measure_rest=True)
    if len(timed) != 1:
        return None
    start, event = timed[0]
    if (
        start
        or event.kind != "rest"
        or event.hidden
        or event.tuplet_id
        or event.duration != span
    ):
        return None
    return replace(event, start=start, measure_rest=True)
