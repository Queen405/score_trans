"""已展开的 voice 行再次 preserve 不得丢失音符。"""

from __future__ import annotations

from fractions import Fraction

from score_trans.domain.notation.render_notation import display_voices
from score_trans.domain.score.voices import preserve_voice_scores
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure


def _source() -> JianpuScore:
    upper = [
        Event(
            kind="note",
            duration=Fraction(1),
            start=Fraction(index),
            voice="1",
            staff="1",
            pitches=[JianpuPitch(index + 1)],
        )
        for index in range(4)
    ]
    lower = Event(
        kind="note",
        duration=Fraction(4),
        start=Fraction(0),
        voice="2",
        staff="1",
        pitches=[JianpuPitch(1, octave=-1)],
    )
    return JianpuScore(
        musicxml_part_id="P1",
        part_staff="1",
        measures=[Measure("1", duration=Fraction(4), events=[*upper, lower])],
    )


def _signature(scores: list[JianpuScore]) -> list[tuple]:
    return [
        (
            score.part_staff,
            measure_index,
            event.start,
            event.duration,
            tuple((pitch.degree, pitch.octave) for pitch in event.pitches),
        )
        for score in scores
        for measure_index, measure in enumerate(score.measures)
        for event in measure.events
        if event.pitches
    ]


def test_preserve_voice_scores_is_idempotent() -> None:
    once = preserve_voice_scores([_source()])
    twice = preserve_voice_scores(once)

    assert len(once) == len(twice) == 2
    assert _signature(twice) == _signature(once)
    assert all(any(event.pitches for event in row.measures[0].events) for row in twice)


def test_display_voices_preserve_is_idempotent() -> None:
    once = display_voices([_source()], "preserve")
    twice = display_voices(once, "preserve")

    assert _signature(twice) == _signature(once)
