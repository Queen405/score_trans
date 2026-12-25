"""多文件 MusicXML 导出 MIDI 的页序与跨页状态继承。"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import mido

from score_trans.exec.export.actions import ExportActions
from score_trans.models.export.schemas import ExportMidiRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService


def _note(step: str, octave: int, duration: int) -> str:
    kind = "dotted-half" if duration == 6 else "quarter"
    dots = "<dot/>" if duration == 6 else ""
    return (
        f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration><type>{kind}</type>{dots}</note>"
    )


def _xml(first_page: bool) -> str:
    attributes = (
        "<attributes><divisions>2</divisions><key><fifths>1</fifths></key>"
        "<time><beats>3</beats><beat-type>4</beat-type></time></attributes>"
        if first_page
        else ""
    )
    tempo = '<direction><sound tempo="100"/></direction>' if first_page else ""
    upper = (
        [("G", 4), ("A", 4), ("B", 4)] if first_page else [("C", 5), ("D", 5), ("E", 5)]
    )
    lower = ("G", 3) if first_page else ("C", 4)
    upper_xml = "".join(_note(step, octave, 2) for step, octave in upper)
    lower_xml = _note(lower[0], lower[1], 6)
    part_list = (
        '<part-list><score-part id="P1"><part-name>Part A</part-name></score-part>'
        '<score-part id="P2"><part-name>Part B</part-name></score-part></part-list>'
    )
    number = 1 if first_page else 2
    return (
        '<score-partwise version="4.0">'
        f"{part_list}"
        f'<part id="P1"><measure number="{number}">{attributes}{tempo}{upper_xml}</measure></part>'
        f'<part id="P2"><measure number="{number}">{attributes}{lower_xml}</measure></part>'
        "</score-partwise>"
    )


def _attacks(track: mido.MidiTrack, ppq: int) -> list[tuple[Fraction, int]]:
    tick = 0
    result = []
    for message in track:
        tick += message.time
        if message.type == "note_on" and message.velocity:
            result.append((Fraction(tick, ppq), message.note))
    return result


def test_multi_file_musicxml_midi_keeps_page_order_and_document_state(
    tmp_path: Path,
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    paths = []
    for index, first_page in enumerate((True, False), start=1):
        path = tmp_path / f"page{index}.musicxml"
        path.write_text(_xml(first_page), encoding="utf-8")
        paths.append(path)
    ids = [uploads.register(path) for path in paths]
    actions = ExportActions(uploads=uploads)

    response = actions.export_midi(
        ExportMidiRequest(musicxml_file_ids=ids, target_key="auto")
    )

    midi_path = uploads.get_path(response.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)
    assert len(midi.tracks) == 2
    ppq = midi.ticks_per_beat
    assert _attacks(midi.tracks[0], ppq) == [
        (Fraction(0), 67),
        (Fraction(1), 69),
        (Fraction(2), 71),
        (Fraction(3), 72),
        (Fraction(4), 74),
        (Fraction(5), 76),
    ]
    assert _attacks(midi.tracks[1], ppq) == [(Fraction(0), 55), (Fraction(3), 60)]
    tempo_events = []
    tick = 0
    for message in midi.tracks[0]:
        tick += message.time
        if message.type == "set_tempo":
            tempo_events.append((tick, round(mido.tempo2bpm(message.tempo))))
    assert tempo_events == [(0, 100)]
