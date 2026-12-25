"""跳房子各演奏遍的显式速度状态不得跨分支泄漏。"""

from __future__ import annotations

from pathlib import Path

import mido
import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.models.score import JianpuScore
from score_trans.services.export.export_service import ExportService

TEXT = "tempo=80\n1=C\n4/4\n|: w1 |\n{1.} tempo=60 w2 :| {2.} w3 | w4 |"


def _tempos(path: Path) -> list[tuple[int, int]]:
    midi = mido.MidiFile(path)
    tick = 0
    result = []
    for message in midi.tracks[0]:
        tick += message.time
        if message.type == "set_tempo":
            result.append((tick, round(mido.tempo2bpm(message.tempo))))
    return result


@pytest.mark.parametrize("source_kind", ["text", "xml"])
def test_second_ending_does_not_inherit_first_ending_tempo(
    source_kind: str, tmp_path: Path
) -> None:
    if source_kind == "text":
        scores: list[JianpuScore] = [parse_jianpu_score(TEXT)]
    else:
        scores = musicxml_to_scores(jianpu_to_musicxml(TEXT), target_key="auto")

    path = ExportService().export_midi_scores(scores, tmp_path / f"{source_kind}.mid")

    ppq = mido.MidiFile(path).ticks_per_beat
    assert _tempos(path) == [(0, 80), (4 * ppq, 60), (8 * ppq, 80)]
