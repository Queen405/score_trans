"""MIDI 按实际演奏位置写拍号元事件。"""

from __future__ import annotations

from pathlib import Path

import mido
import pytest

from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.services.export.export_service import ExportService


def _time_signatures(path: Path) -> list[tuple[int, int, int]]:
    midi = mido.MidiFile(path)
    tick = 0
    result = []
    for message in midi.tracks[0]:
        tick += message.time
        if message.type == "time_signature":
            result.append((tick, message.numerator, message.denominator))
    return result


def test_mid_score_time_signature_is_written(tmp_path: Path) -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 |\n3/4\nw2 |")

    path = ExportService().export_midi(score, tmp_path / "meter.mid")

    ppq = mido.MidiFile(path).ticks_per_beat
    assert _time_signatures(path) == [(0, 4, 4), (4 * ppq, 3, 4)]


@pytest.mark.parametrize("source", ["text", "repeat"])
def test_time_signatures_follow_performance_not_skipped_house(
    source: str, tmp_path: Path
) -> None:
    body = "1=C\n4/4\nw1 |\n3/4\nw2 |"
    if source == "repeat":
        body = "1=C\n4/4\n|: w1 |\n{1.} 3/4 w2 :| {2.} w3 |"
    score = parse_jianpu_score(body)

    path = ExportService().export_midi(score, tmp_path / f"{source}-meter.mid")

    ppq = mido.MidiFile(path).ticks_per_beat
    expected = [(0, 4, 4), (4 * ppq, 3, 4)]
    if source == "repeat":
        expected.append((8 * ppq, 4, 4))
    assert _time_signatures(path) == expected
