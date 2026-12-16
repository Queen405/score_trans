"""Prepare display notation without rewriting source text or its offsets."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import groupby

from ...models.common.types import AccidentalMode, PolyphonyMode, TargetKeyOrAuto
from ...models.score import Event, JianpuScore, Measure
from .accidentals import score_with_accidental_mode
from .pitch_spelling import jianpu_pitch_to_written, written_pitch_to_jianpu_respelled
from ..sources.provenance import merged_event_sources
from ..score.voices import collect_voice_plan, measure_lanes, preserve_voice_scores


def display_score(score: JianpuScore, key: str, mode: AccidentalMode) -> JianpuScore:
    if key != "auto" and (
        score.target_key != key or any(m.target_key != key for m in score.measures)
    ):
        score = deepcopy(score)
        score.target_key = key
        for measure in score.measures:
            if measure.target_key != key:
                _spell_measure(measure, key, mode)
    return score_with_accidental_mode(score, accidental_mode=mode)


def _spell_measure(measure: Measure, key: str, mode: AccidentalMode) -> None:
    for event in measure.events:
        for pitch in (*event.pitches, *event.grace_before, *event.grace_after):
            if not 1 <= pitch.degree <= 7:
                continue
            written = jianpu_pitch_to_written(
                pitch.degree, pitch.accidental, pitch.octave, measure.target_key
            )
            pitch.degree, pitch.accidental, pitch.octave = (
                written_pitch_to_jianpu_respelled(*written, key, accidental_mode=mode)
            )
            pitch.accidental_text = None
            pitch.step = None
        if event.pitches:
            event.source_token = None
    measure.target_key = key


def display_voices(
    scores: list[JianpuScore],
    mode: PolyphonyMode,
    accidentals: AccidentalMode = "auto",
    *,
    display_key: TargetKeyOrAuto = "auto",
    voice_rows: int = 1,
) -> list[JianpuScore]:
    """Carry the applied notation into each editable measure without changing the source."""
    return [
        replace(
            score,
            measures=[
                replace(
                    m,
                    display_voices=mode,
                    display_accidentals=accidentals,
                    display_key=display_key,
                )
                for m in score.measures
            ],
        )
        for score in _voice_rows(scores, mode, voice_rows)
    ]


def _voice_rows(
    scores: list[JianpuScore], mode: PolyphonyMode, voice_rows: int
) -> list[JianpuScore]:
    if mode == "preserve":
        # All rows share the complete source measure. Keep rows that are silent in this draft.
        plan = collect_voice_plan(scores)
        for staff, voices in plan.items():
            if voice_rows > 1 and len(voices) < voice_rows:
                plan[staff] = tuple(str(i + 1) for i in range(voice_rows))
        return preserve_voice_scores(scores, voice_plan=plan, keep_measure_rests=True)
    if mode == "flatten":
        return [
            replace(score, measures=[_merge_measure(m) for m in score.measures])
            for score in scores
        ]
    return scores


def _merge_measure(measure: Measure) -> Measure:
    # 单一和弦无法保留各声线独立的八度线和力度范围。
    if measure.ranges:
        return measure
    lanes = measure_lanes(measure)
    if len(lanes) < 2:
        return measure
    ordered = sorted(
        (e for _, lane in lanes for e in lane), key=lambda e: e.start or Fraction(0)
    )
    events = _merge_onsets(ordered)
    return _with_beats(measure, events) if events is not None else measure


def _merge_onsets(ordered: list[Event]) -> list[Event] | None:
    """A chord has one duration. Keep independent lanes for overlapping rhythms."""
    events: list[Event] = []
    end = Fraction(0)
    for start, group in groupby(ordered, key=lambda e: e.start or Fraction(0)):
        simultaneous = list(group)
        if start < end:
            if all(_plain_rest(e) and start + e.duration <= end for e in simultaneous):
                continue
            return None
        merged = _merged_onset(simultaneous, start)
        if merged is None:
            return None
        events.append(merged)
        end = start + merged.duration
    return events


def _with_beats(measure: Measure, events: list[Event]) -> Measure:
    return replace(
        measure,
        events=events,
        beats=[
            replace(
                beat,
                events=[
                    e
                    for e in events
                    if beat.start <= (e.start or 0) < beat.start + beat.duration
                ],
            )
            for beat in measure.beats
        ],
    )


def _merged_onset(group: list[Event], start: Fraction) -> Event | None:
    """Only share a stem when it can represent every sounding event."""
    if any(_independent_notation(e) for e in group):
        return None
    notes = [e for e in group if e.pitches]
    if not notes:
        return _rest_onset(group, start)
    if len({e.duration for e in notes}) != 1:
        return None
    first = _chord_carrier(group, notes[0])
    if first is None:
        return None
    sources, roles = merged_event_sources(notes)
    return replace(
        first,
        start=start,
        voice=None,
        source_token=None,
        pitches=[pitch for event in notes for pitch in event.pitches],
        source_ids=sources,
        source_roles=roles,
    )


def _independent_notation(event: Event) -> bool:
    """Spans and text belong to one voice and must retain its identity."""
    return any(
        (
            event.tie_start,
            event.tie_stop,
            event.slur_start,
            event.slur_stop,
            event.trill_start,
            event.trill_stop,
            event.slide_start,
            event.slide_stop,
            event.grace_before,
            event.grace_after,
            event.lyric,
            event.lyrics,
            event.tuplet_id,
            event.tuplet_spans,
            event.beams,
        )
    )


def _has_marks(event: Event) -> bool:
    return any(
        (
            event.dynamic,
            event.articulation,
            event.articulations,
            event.ornaments,
            event.technical,
        )
    )


def _plain_rest(event: Event) -> bool:
    return (
        event.kind == "rest"
        and not _has_marks(event)
        and not _independent_notation(event)
    )


def _rest_onset(group: list[Event], start: Fraction) -> Event | None:
    """A marked rest can only replace unmarked rests of the same length."""
    marked = [e for e in group if _has_marks(e)]
    if len(marked) > 1 or len({e.duration for e in group}) > 1:
        return None
    return replace(marked[0] if marked else group[0], start=start, voice=None)


def _chord_carrier(group: list[Event], default: Event) -> Event | None:
    """Keep the marked note as the chord carrier. Conflicting marks require separate lanes."""
    marked = [e for e in group if _has_marks(e)]
    if not marked:
        return default
    return marked[0] if len(marked) == 1 and marked[0].pitches else None
