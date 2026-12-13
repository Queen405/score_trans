"""Desktop page requests, score alignment and sounding pitch invariants."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from itertools import combinations, product
from pathlib import Path

import mido
import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import get_render_actions
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.exec.render.actions import RenderActions
from score_trans.models.score import JianpuScore
from score_trans.models.settings.config import ToolConfig
from score_trans.services.export.export_service import ExportService
from score_trans.services.files.upload_service import UploadService
from score_trans.services.render.main import render_scores_a4_publication_pages


def _pianos(index: int, groups: tuple[int, ...]) -> str:
    return f"// @page {index}\n" + "".join(
        f'// @part {number} name="Piano (staff {staff})" group={group}\n{group} 2 3 4 |\n'
        for number, (group, staff) in enumerate(product(groups, (1, 2)), 1)
    )


@pytest.mark.parametrize("mode", ["auto", "preserve"])
def test_piano_page_subsets_roundtrip(mode: str) -> None:
    full = (1, 2, 3)
    choices = [c for n in (1, 2, 3) for c in combinations(full, n)]
    for pages in product(choices, repeat=3):
        if all(len(row) == 1 for row in pages):
            continue
        source = "".join(_pianos(i, row) for i, row in enumerate(pages, 1))
        scores = parse_jianpu_scores(source)
        text = scores_to_jianpu_document(scores, polyphony_mode=mode).text
        actual = parse_jianpu_scores(text)
        assert [(s.page_index, s.part_group, s.part_staff) for s in actual] == [
            (i, g, str(staff))
            for i, row in enumerate(pages)
            for g, staff in product(row, (1, 2))
        ], pages


@pytest.mark.parametrize(
    "sign,stop,mark", [("<", "!", "dynamic-wedge"), ("8+", "8!", "octave-line")]
)
def test_absent_track_has_no_borrowed_marks(sign: str, stop: str, mark: str) -> None:
    src = '// @page 1\n// @part 1 name="A"\n1 2 3 4 |\n// @part 2 name="B"\n5 6 7 1 |\n// @page 2\n// @part 1 name="A"\n'
    src += f"{chr(92)}{sign} 1 2 3 4 {chr(92)}{stop} |"
    svg = render_scores_a4_publication_pages(parse_jianpu_scores(src))[0].svg
    single = render_scores_a4_publication_pages(
        parse_jianpu_scores(src.splitlines()[-1])
    )[0].svg
    assert svg.count(mark) == single.count(mark) > 0


@pytest.fixture
def desktop(tmp_path: Path) -> tuple[TestClient, UploadService]:
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_render_actions] = lambda: RenderActions(
        uploads=uploads
    )
    return TestClient(app), uploads


@pytest.mark.parametrize("accidental", ["auto", "sharp", "flat"])
@pytest.mark.parametrize("strict", [False, True])
def test_desktop_split_pages_keep_late_groups_and_ranges(
    desktop: tuple[TestClient, UploadService], strict: bool, accidental: str
) -> None:
    client, uploads = desktop
    data = json.loads(
        (Path(__file__).parent / "fixtures/desktop_cross_page.json").read_text(
            encoding="utf8"
        )
    )
    response = client.post(
        "/render/batch-a4",
        json={
            "pages": data["pages"],
            "strict_syntax": strict,
            "accidental_mode": accidental,
        },
    )
    assert response.status_code == 200, response.text
    svg = uploads.get_path(response.json()["svg_file_id"]).read_text(encoding="utf8")
    assert svg.count("system-bracket") == 1 and "语法错误" not in svg
    assert svg.count("dynamic-wedge") == 2
    assert "octave-line" in svg


def test_desktop_split_pages_reject_conflicting_declaration(
    desktop: tuple[TestClient, UploadService],
) -> None:
    client, _ = desktop
    pages = [
        {"jianpu_text": f'// @part 1 name="A" group={g}\n1 2 3 4 |'} for g in (1, 2)
    ]
    response = client.post(
        "/render/batch-a4", json={"pages": pages, "strict_syntax": True}
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["key"] == "diagnostic.groupConflict"
    assert error["params"]["sourcePage"] == 2 and error["params"]["line"] == 1


def _notes(scores: list[JianpuScore], path: Path) -> list[list[int]]:
    ExportService().export_midi_scores(scores, path)
    tracks = [
        [m.note for m in track if m.type == "note_on" and m.velocity]
        for track in mido.MidiFile(path).tracks
    ]
    return [t for t in tracks if t]


@pytest.mark.parametrize("mode", ["auto", "preserve", "flatten"])
@pytest.mark.parametrize("voice", [None, "1", "2", "5"])
def test_sounding_pitch_after_octave_conversion(
    tmp_path: Path, mode: str, voice: str | None
) -> None:
    root = ET.fromstring(jianpu_to_musicxml(r"\8+ 1 2 3 4 \8! & 5 6 7 1 |"))
    for direction in root.findall(".//direction"):
        if direction.find("direction-type/octave-shift") is None:
            continue
        v = direction.find("voice")
        if v is not None:
            direction.remove(v)
        if voice:
            ET.SubElement(direction, "voice").text = voice
    if voice == "5":
        for node in root.findall(".//note/voice"):
            if node.text == "2":
                node.text = "5"
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"), target_key="C")
    before = _notes(scores, tmp_path / "original.mid")[0]
    text = scores_to_jianpu_document(scores, polyphony_mode=mode).text
    after = _notes(parse_jianpu_scores(text), tmp_path / "after.mid")
    lanes = [before[::2], before[1::2]]
    expected = {"auto": [before], "preserve": lanes, "flatten": [lanes[0] + lanes[1]]}
    assert after == expected[mode], text


@pytest.mark.parametrize("mode", ["auto", "preserve", "flatten"])
@pytest.mark.parametrize("sign", ["8+", "8-", "15+", "15-"])
def test_sounding_pitch_across_pages_and_graces(
    tmp_path: Path, mode: str, sign: str
) -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n' + chr(92) + sign + " 1 2 3 4 |\n"
        '// @page 2\n// @part 1 name="A"\n' + r"^q{2,#3} ^h{5} [1+3+5] 2 3 4 \8! |"
    )
    source = parse_jianpu_scores(text)
    expected = _notes(source, tmp_path / "source.mid")
    rewritten = scores_to_jianpu_document(source, polyphony_mode=mode).text
    assert _notes(parse_jianpu_scores(rewritten), tmp_path / "written.mid") == expected


@pytest.mark.parametrize("mode", ["auto", "preserve", "flatten"])
def test_unmatched_musicxml_octave_does_not_change_pitch(
    tmp_path: Path, mode: str
) -> None:
    root = ET.fromstring(jianpu_to_musicxml(r"\8+ 1 2 3 4 \8! |"))
    m = root.find(".//measure")
    assert m is not None
    m.remove(m.findall("direction")[-1])
    original = musicxml_to_scores(ET.tostring(root, encoding="unicode"), target_key="C")
    expected = _notes(original, tmp_path / "original.mid")
    text = scores_to_jianpu_document(original, polyphony_mode=mode).text
    assert _notes(parse_jianpu_scores(text), tmp_path / "after.mid") == expected


def test_overlapping_octave_numbers_preserve_pitch(tmp_path: Path) -> None:
    root = ET.fromstring(jianpu_to_musicxml(r"\8+ 1 2 3 4 \8! |"))
    measure = root.find(".//measure")
    assert measure is not None
    for index, kind in [(3, "stop"), (1, "up")]:
        measure.insert(
            list(measure).index(measure.findall("note")[index]),
            ET.fromstring(
                f'<direction><direction-type><octave-shift number="2" size="15" type="{kind}"/></direction-type><voice>1</voice></direction>'
            ),
        )
    original = musicxml_to_scores(ET.tostring(root, encoding="unicode"), target_key="C")
    text = scores_to_jianpu_document(original).text
    assert _notes(original, tmp_path / "before.mid") == _notes(
        parse_jianpu_scores(text), tmp_path / "after.mid"
    )


def test_unmarked_desktop_pages_pair_without_source_headers(
    desktop: tuple[TestClient, UploadService],
) -> None:
    client, uploads = desktop
    pages = [{"jianpu_text": body} for body in [r"\< 1 2 3 4 |", r"5 6 7 1 \! |"]]
    response = client.post(
        "/render/batch-a4", json={"pages": pages, "strict_syntax": True}
    )
    assert response.status_code == 200, response.text
    svg = uploads.get_path(response.json()["svg_file_id"]).read_text(encoding="utf8")
    assert svg.count("dynamic-wedge") == 2
