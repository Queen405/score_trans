"""局部声线结构错误在试听时只静音对应声线。"""

from __future__ import annotations

from pathlib import Path

import mido
import pytest

from score_trans.exec.export.actions import ExportActions
from score_trans.models.export.schemas import ExportMidiTextRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService


@pytest.mark.parametrize(
    ("body", "muted_lane", "note_count"),
    [
        ("1 2 3 4 & w1 q2 q3 q4 | 5 6 7 1 |", 2, 8),
        ("1 2 & & 3 4 | 5 6 7 1 |", 2, 8),
        ("1 2 & | 5 6 7 1 |", 2, 6),
        ("& 1 2 3 4 | 5 6 7 1 |", 1, 8),
        ("^q{2} & 1 2 3 4 | 5 6 7 1 |", 1, 8),
    ],
)
def test_lane_structure_errors_mute_only_the_bad_lane(
    body: str, muted_lane: int, note_count: int, tmp_path: Path
) -> None:
    actions = ExportActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "work"))
    )
    text = f"1=C\n4/4\n{body}"

    response = actions.export_midi_text(
        ExportMidiTextRequest(jianpu_text=text, playback_preview=True)
    )

    assert [(item.measure, item.lane) for item in response.muted_lanes] == [
        (1, muted_lane)
    ]
    midi_path = actions.uploads.get_path(response.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)
    attacks = [
        message
        for track in midi.tracks
        for message in track
        if message.type == "note_on" and message.velocity
    ]
    assert len(attacks) == note_count
