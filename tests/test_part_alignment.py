from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import mido
import pytest
from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_scores
from score_trans.domain.playback.playback_timeline import score_parts
from score_trans.exec.render.actions import RenderActions
from score_trans.models.render.schemas import BatchRenderPageRequest, BatchRenderRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.export.midi_writer import write_midi
from score_trans.services.files.upload_service import UploadService


def _page(*lines: str) -> str:
    return "".join(
        f'// @part {i} name="{name}"\n1=C\n4/4\n{notes} |\n'
        for i, (name, notes) in enumerate((line.split(":") for line in lines), 1)
    )


def _document(pages: list[str]) -> str:
    return "".join(f"// @page {i}\n{page}" for i, page in enumerate(pages, 1))


@pytest.mark.parametrize(
    ("pages", "ticks"),
    [
        ([_page("A:w1"), _page("A:w2", "B:w3")], [1920]),
        ([_page("A:w1", "B:w4"), _page("A:w2"), _page("A:w5", "B:w3")], [0, 3840]),
        ([_page("A:w1", "B:w4"), _page("B:w3", "A:w2")], [0, 1920]),
        ([_page("A:w1", "B:w4"), _page("B:w3")], [0, 1920]),
    ],
)
def test_render_midi_and_xml_use_the_same_staff_clock(
    tmp_path: Path, pages: list[str], ticks: list[int]
) -> None:
    text = _document(pages)
    scores = parse_jianpu_scores(text)
    track = next(p for p in score_parts(scores) if p[0].part_name == "B")
    assert len(track) == len(pages)
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    result = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=[BatchRenderPageRequest(jianpu_text=p) for p in pages])
    )
    boxes = [b for page in result.pages for b in page.measure_boxes]
    assert len(boxes) == len(scores)
    assert all(b.measure_number == b.source_page_index + 1 for b in boxes)
    events = [
        (n.get("data-note-token"), int(n.attrib["data-playback-tick"]))
        for page in result.pages
        for n in ET.parse(uploads.get_path(page.svg_file_id)).iter()
        if "data-playback-tick" in n.attrib
    ]
    assert ("w3", ticks[-1]) in events
    path = write_midi(
        scores, tmp_path / "parts.mid", text_source=None, require_playable_notes=True
    )
    midi = next(track for track in mido.MidiFile(path).tracks if track.name == "B")
    now = 0
    starts = []
    for msg in midi:
        now += msg.time
        if msg.type == "note_on" and msg.velocity:
            starts.append((msg.note, now))
    assert [tick for _, tick in starts] == ticks
    assert starts[-1][0] == 64
    xml = ET.fromstring(jianpu_to_musicxml(text))
    part_id = xml.find("part-list/score-part[part-name='B']").get("id")
    ms = xml.findall(f"part[@id='{part_id}']/measure")
    assert len(ms) == len(pages)
    assert ms[-1].findtext("note/pitch/step") == "E"
    for i, m in enumerate(ms):
        if i * 1920 not in ticks:
            assert m.find("note/rest[@measure='yes']") is not None


def test_absent_staff_respects_meter_rest_runs_and_does_not_borrow_source() -> None:
    pages = [
        _page("A:w0 |*3").replace("4/4", "3/4").replace("*3 |", "*3"),
        _page("B:w2", "A:w1"),
    ]
    scores = parse_jianpu_scores(_document(pages))
    group = next(g for g in score_parts(scores) if g[0].part_name == "B")
    assert len(group[0].measures) == 3
    assert group[0].measures[0].multi_rest_count == 3
    assert all(
        m.duration == 3 and m.source_start_utf16 is None and not m.text_blocks
        for m in group[0].measures
    )
    assert group[1].measures[0].events[0].pitches[0].degree == 2
    assert len(scores) == 3 and scores[0].measures[0].source_start_utf16 is not None


def test_same_name_staves_stay_together_when_singer_joins() -> None:
    piano = ("Piano (staff 1):w1", "Piano (staff 2):w5")
    text = _document([_page(*piano), _page("Solo:w4", *piano)])
    root = ET.fromstring(jianpu_to_musicxml(text))
    assert len(root.findall("part")) == 2
    piano_part = next(
        p
        for p in root.findall("part")
        if p.findtext("measure/attributes/staves") == "2"
    )
    assert [
        [n.findtext("pitch/step") for n in m.findall("note")]
        for m in piano_part.findall("measure")
    ] == [["C", "G"], ["C", "G"]]
