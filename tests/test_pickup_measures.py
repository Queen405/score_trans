"""弱起与首尾不完全小节的文本和 MIDI 时长回归。"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import mido
import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.models.score import JianpuScore
from score_trans.services.export.export_service import ExportService


def _xml(durations: list[int], *, implicit: bool = False) -> str:
    measures = []
    for index, duration in enumerate(durations, 1):
        marker = ' implicit="yes"' if implicit and index == 1 else ""
        measures.append(
            f'<measure number="{index}"{marker}>'
            + (
                "<attributes><divisions>1</divisions><time><beats>4</beats>"
                "<beat-type>4</beat-type></time></attributes>"
                if index == 1
                else ""
            )
            + "<note><pitch><step>G</step><octave>4</octave></pitch>"
            + f"<duration>{duration}</duration><type>whole</type></note></measure>"
        )
    return (
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>P</part-name></score-part></part-list><part id="P1">'
        + "".join(measures)
        + "</part></score-partwise>"
    )


def _onsets(scores: list[JianpuScore], target: Path) -> list[tuple[Fraction, int]]:
    ExportService().export_midi_scores(scores, target, require_playable_notes=True)
    midi = mido.MidiFile(target)
    result: list[tuple[Fraction, int]] = []
    for track in midi.tracks:
        tick = 0
        for message in track:
            tick += message.time
            if message.type == "note_on" and message.velocity:
                result.append((Fraction(tick, midi.ticks_per_beat), message.note))
    return sorted(result)


@pytest.mark.parametrize(
    ("durations", "implicit", "expected_meter"),
    [([1, 4], True, "1/4"), ([1, 4], False, "1/4"), ([4, 1], False, "1/4")],
)
def test_incomplete_measures_keep_actual_playback_duration(
    durations: list[int], implicit: bool, expected_meter: str, tmp_path: Path
) -> None:
    source = musicxml_to_scores(_xml(durations, implicit=implicit), target_key="auto")

    assert [measure.duration for measure in source[0].measures] == [
        Fraction(value) for value in durations
    ]
    assert all(not measure.validation_errors for measure in source[0].measures)
    expected = _onsets(source, tmp_path / "source.mid")
    assert [onset for onset, _ in expected] == [Fraction(0), Fraction(durations[0])]

    text = scores_to_jianpu_text(source)
    reparsed = parse_jianpu_score(text)
    assert expected_meter in text
    assert all(not measure.validation_errors for measure in reparsed.measures)
    assert _onsets([reparsed], tmp_path / "after.mid") == expected
