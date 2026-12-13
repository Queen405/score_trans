"""Prepare display notation without rewriting source text or its offsets."""

from __future__ import annotations

from copy import deepcopy

from ..models.common.types import AccidentalMode
from ..models.score import JianpuScore, Measure
from .accidentals import score_with_accidental_mode
from .pitch_spelling import jianpu_pitch_to_written, written_pitch_to_jianpu_respelled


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
