"""将和弦内独立延音的音高放进并行声线，沿用普通简谱的延音语义。"""

from __future__ import annotations

from fractions import Fraction

from ....models.score import Event, JianpuPitch, Measure
from ...score.voices import LaneKey, lane_key


def _partial(event: Event) -> bool:
    return len({(p.tie_start, p.tie_stop) for p in event.pitches}) > 1


def _continuations(events: list[Event]) -> set[Fraction]:
    return {
        p.midi
        for e in events
        for p in e.pitches
        if p.midi is not None and (p.tie_start or p.tie_stop)
    }


def _runs(events: list[Event]) -> list[list[Event]]:
    groups: list[list[Event]] = []
    for event in events:
        if (
            not groups
            or not any(p.tie_stop for p in event.pitches)
            or not any(p.tie_start for p in groups[-1][-1].pitches)
        ):
            groups.append([])
        groups[-1].append(event)
    return groups


def _set_notes(event: Event, pitches: list[JianpuPitch]) -> None:
    event.pitches = pitches
    event.tie_start = pitches[0].tie_start
    event.tie_stop = pitches[0].tie_stop


def _split_run(
    events: list[Event], voices: dict[Fraction, str]
) -> dict[int, list[Event]]:
    extra: dict[int, list[Event]] = {}
    for event in events:
        primary = []
        for pitch in event.pitches:
            if pitch.midi not in voices:
                primary.append(pitch)
                continue
            tone = _secondary_tone(event, pitch, voices)
            extra.setdefault(id(event), []).append(tone)
        if primary:
            _set_notes(event, primary)
        else:
            tone = extra[id(event)].pop(0)
            extra[id(event)].append(
                Event(
                    kind="rest",
                    duration=event.duration,
                    staff=event.staff,
                    voice=event.voice,
                    start=event.start,
                )
            )
            event.voice = tone.voice
            _set_notes(event, tone.pitches)
    return extra


def _split_lane(
    events: list[Event], first_voice: int, excluded: set[int]
) -> dict[int, list[Event]]:
    extra: dict[int, list[Event]] = {}
    for group in _runs(events):
        if any(id(e) in excluded for e in group) or not any(_partial(e) for e in group):
            continue
        pitches = sorted(_continuations(group))
        # 全部音高均有连线时，固定一个音高留在原声线，避免跨小节时声线重排。
        if all(all(p.midi in pitches for p in e.pitches) for e in group):
            pitches = pitches[1:]
        extra.update(
            _split_run(group, {p: str(first_voice + i) for i, p in enumerate(pitches)})
        )
    return extra


def split_chord_ties(measures: list[Measure]) -> None:
    """沿原谱的声线跨小节分配延音，保持同一音高的延音链。"""
    excluded = {
        id(e) for m in measures if m.span_duration > m.duration for e in m.events
    }
    lanes: dict[LaneKey, list[Event]] = {}
    for m in measures:
        for event in m.events:
            lanes.setdefault(lane_key(event), []).append(event)
    next_voice = (
        max((int(v) for _, v in lanes if v.isdecimal() and len(v) < 10), default=0) + 1
    )
    extra: dict[int, list[Event]] = {}
    for events in lanes.values():
        additions = _split_lane(events, next_voice, excluded)
        extra.update(additions)
        next_voice += sum(map(len, additions.values()))
    if extra:
        for m in measures:
            _expand_events(m, extra)


def _expand_events(measure: Measure, extra: dict[int, list[Event]]) -> None:
    def expand(events: list[Event]) -> list[Event]:
        return [item for e in events for item in (e, *extra.get(id(e), ()))]

    measure.events = expand(measure.events)
    for beat in measure.beats:
        beat.events = expand(beat.events)


def _secondary_tone(
    event: Event, pitch: JianpuPitch, voices: dict[Fraction, str]
) -> Event:
    tone = Event(
        kind="note",
        duration=event.duration,
        start=event.start,
        staff=event.staff,
        voice=voices[pitch.midi],
        dotted=event.dotted,
        beams=event.beams,
        tuplet_count=event.tuplet_count,
        tuplet_normal_count=event.tuplet_normal_count,
    )
    _set_notes(tone, [pitch])
    if pitch.source_id:
        tone.source_ids = [pitch.source_id]
        tone.source_roles = {"note": [pitch.source_id]}
    return tone
