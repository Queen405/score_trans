from __future__ import annotations

import hashlib
import json
from pathlib import Path

import mido
import pytest
from fastapi.testclient import TestClient

from score_trans.api.app import create_app
from score_trans.api.dependencies import get_export_actions
from score_trans.exec.export.actions import ExportActions
from score_trans.models.common.errors import JianpuValidationError, NoPlayableNotesError
from score_trans.models.export.schemas import ExportMidiTextRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService


@pytest.fixture
def actions(tmp_path: Path) -> ExportActions:
    return ExportActions(uploads=UploadService(ToolConfig(work_dir=tmp_path / "work")))


def generate(actions: ExportActions, text: str, preview: bool = True):
    response = actions.export_midi_text(
        ExportMidiTextRequest(jianpu_text=text, playback_preview=preview)
    )
    path = actions.uploads.get_path(response.file_id)
    assert path is not None
    return response, mido.MidiFile(path), path


def notes(midi: mido.MidiFile):
    result = []
    for track in midi.tracks:
        tick = 0
        events = []
        for msg in track:
            tick += msg.time
            if msg.type in {"note_on", "note_off"}:
                events.append((tick, msg.type, msg.note, msg.velocity))
        result.append(events)
    return result


def markers(midi: mido.MidiFile):
    prefix = "score-trans-playback:"
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == "marker" and msg.text.startswith(prefix):
                yield tick, json.loads(msg.text[len(prefix) :])


@pytest.mark.parametrize(
    ("text", "expected", "lanes"),
    [
        (
            "4/4\n1 2 3 4 | 5 BAD 7 | 1 2 3 4 |",
            "4/4\n1 2 3 4 | w0 | 1 2 3 4 |",
            [(2, 1)],
        ),
        (
            "3/8\nq1 | BAD | BAD | q3 q4 q5 |",
            "3/8\nq1 | w0 | w0 | q3 q4 q5 |",
            [(2, 1), (3, 1)],
        ),
        ("4/4\n1 BAD & w5 | w3 & w4 |", "4/4\nw0 & w5 | w3 & w4 |", [(1, 1)]),
        ("4/4\n1 2 3 4 & BAD | w3 & w4 |", "4/4\n1 2 3 4 & w0 | w3 & w4 |", [(1, 2)]),
        (
            "4/4\nBAD & w5 & BAD | w3 & w4 & w5 |",
            "4/4\nw0 & w5 & w0 | w3 & w4 & w5 |",
            [(1, 1), (1, 3)],
        ),
        ("4/4\n1 2 3 4~ | BAD | ~4 3 2 1 |", "4/4\n1 2 3 4 | w0 | 4 3 2 1 |", [(2, 1)]),
        ("4/4\n|: 1 BAD | w2 :| w3 |", "4/4\n|: w0 | w2 :| w3 |", [(1, 1)]),
        ("4/4\n1 BAD *2 | w3 |", "4/4\nw0 *2 | w3 |", [(1, 1)]),
        ("4/4\nw1 | 2 3 4 5 ^lh", "4/4\nw1 | w0", [(2, 1)]),
        ("4/4\nw1 | w0 2 & w5 | w3 |", "4/4\nw1 | w0 & w5 | w3 |", [(2, 1)]),
    ],
)
def test_recovery_matches_equivalent_rest_score(actions, text, expected, lanes):
    response, actual, _ = generate(actions, text)
    _, reference, _ = generate(actions, expected, False)
    assert notes(actual) == notes(reference)
    assert [(r.measure, r.lane) for r in response.muted_lanes] == lanes
    assert [x for x in markers(actual) if x[1]["kind"] == "measure"] == [
        x for x in markers(reference) if x[1]["kind"] == "measure"
    ]
    assert (
        next(markers(actual))[1]["text_hash"]
        == hashlib.sha256(text.encode()).hexdigest()
    )
    for _, payload in markers(actual):
        for source_range in payload.get("ranges", []):
            raw = text.encode("utf-16-le")
            token = raw[source_range["start"] * 2 : source_range["end"] * 2].decode(
                "utf-16-le"
            )
            assert token.strip()
            assert "BAD" not in token
    with pytest.raises(JianpuValidationError):
        generate(actions, text, False)


def test_other_part_sets_longer_measure_length(actions):
    text = (
        '// @part 1 name="A"\n4/4\nw1 | BAD | w2 |\n'
        '// @part 2 name="B"\n4/4\nw3 | w4 5 | w6 |'
    )
    response, midi, _ = generate(actions, text)
    assert [(r.part, r.measure) for r in response.muted_lanes] == [(1, 2)]
    ppq = midi.ticks_per_beat
    first = [tick for tick, kind, _, _ in notes(midi)[0] if kind == "note_on"]
    second = [tick for tick, kind, _, _ in notes(midi)[1] if kind == "note_on"]
    assert first == [0, 9 * ppq]
    assert second == [0, 4 * ppq, 8 * ppq, 9 * ppq]


@pytest.mark.parametrize(
    "text",
    [
        "4/4\nw1 | BAD | tempo=0\nw2 |",
        "4/4\nw1 | BAD tempo=0 | w2 |",
        "4/4\nw1 | BAD | 0/4 w2 |",
        "4/4\nw1 | BAD {x.} | w2 |",
        "4/4\nw1 | BAD *x | w2 |",
        "4/4\nw1 | BAD | & w2 |",
        "4/4\nw1 | BAD | w2 3 & w4 |",
        "// @page 2\n4/4\nBAD | w1 |",
    ],
)
def test_structural_errors_still_fail(actions, text):
    with pytest.raises(JianpuValidationError):
        generate(actions, text)


@pytest.mark.parametrize("text", ["4/4\nBAD | BAD |", "4/4\nw0 |"])
def test_no_playable_notes(actions, text):
    with pytest.raises(NoPlayableNotesError):
        generate(actions, text)


def test_clean_score_identical_and_repair_restores_notes(actions):
    text = "4/4\n1 | w2 3 | w4 |"  # intentionally under/overfull, valid syntax
    response, _, strict = generate(actions, text, False)
    preview, _, tolerant = generate(actions, text)
    assert not response.muted_lanes and not preview.muted_lanes
    assert strict.read_bytes() == tolerant.read_bytes()
    _, broken, _ = generate(actions, text.replace("w2 3", "BAD"))
    _, repaired, _ = generate(actions, text)
    assert notes(broken) != notes(repaired)


def test_single_part_page_label(actions):
    text = "// @page 1\n4/4\nw1 |\n// @page 2\nBAD | w2 |"
    response, _, _ = generate(actions, text)
    assert [(r.page, r.part, r.measure) for r in response.muted_lanes] == [(2, 1, 2)]


def test_real_bach_score_recovery_preserves_other_track_and_timeline(actions):
    text = (Path(__file__).parent / "fixtures/bach_playback_pages.jianpu").read_text(
        encoding="utf-8"
    )
    broken = text.replace("s#5, s4 s3 s2 s1 s7, |", "s#5, s4 BAD s2 s1 s7, |", 1)
    expected = text.replace("s#5, s4 s3 s2 s1 s7, |", "w0 |", 1)
    resp, actual, _ = generate(actions, broken)
    _, manual, _ = generate(actions, expected, False)
    _, original, _ = generate(actions, text, False)
    assert [(r.page, r.part, r.measure, r.lane) for r in resp.muted_lanes] == [
        (1, 1, 2, 1)
    ]
    assert notes(actual) == notes(manual)
    assert notes(actual)[1] == notes(original)[1]
    assert [x for x in markers(actual) if x[1]["kind"] == "measure"] == [
        x for x in markers(original) if x[1]["kind"] == "measure"
    ]


def test_api_only_preview_is_tolerant(actions):
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_export_actions] = lambda: actions
    client = TestClient(app)
    body = {"jianpu_text": "4/4\nw1 | BAD | w2 |"}
    assert client.post("/export/midi-text", json=body).status_code == 400
    response = client.post("/export/midi-text", json={**body, "playback_preview": True})
    assert response.status_code == 200
    assert response.json()["muted_lanes"] == [
        {"page": 1, "part": 1, "part_name": "", "measure": 2, "lane": 1}
    ]
    response = client.post(
        "/export/midi-text", json={"jianpu_text": "w0 |", "playback_preview": True}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "no_playable_notes"


@pytest.mark.parametrize("broken", ["w2 8", "w2 $18$", "h2 9 h3"])
def test_recovery_preserves_known_overfull_rhythm(actions, broken):
    _, midi, _ = generate(actions, f"4/4\nw1 | {broken} | w3 |")
    assert [tick for tick, kind, _, _ in notes(midi)[0] if kind == "note_on"] == [
        0,
        9 * midi.ticks_per_beat,
    ]


def test_local_lyric_error_mutes_only_its_corresponding_measure(actions):
    text = "4/4\nw1 | w2 | w3 |\n/L: 0 | q{broken | 0 /"
    result, actual, _ = generate(actions, text)
    _, reference, _ = generate(actions, "4/4\nw1 | w0 | w3 |", False)
    assert [(r.measure, r.lane) for r in result.muted_lanes] == [(2, 1)]
    assert notes(actual) == notes(reference)
    with pytest.raises(JianpuValidationError):
        generate(actions, text, False)


def test_ambiguous_lyric_structure_remains_strict(actions):
    with pytest.raises(JianpuValidationError):
        generate(actions, "4/4\nw1 | BAD | w3 |\n/L: 0 |")
    with pytest.raises(JianpuValidationError):
        generate(actions, "4/4\nw1 | BAD |\n/L: 0 | 0 | q{broken /")


def test_muted_utf16_ranges_and_page_numbers(actions):
    text = (
        '\ufeff// @page 1\r\n// @part 1 name="😀"\r\n4/4\r\nw1 |\r\n'
        '// @page 2\r\n// @part 1 name="😀"\r\nBAD | w3 |'
    )
    result, midi, _ = generate(actions, text)
    assert [(r.page, r.measure, r.part_name) for r in result.muted_lanes] == [
        (2, 2, "😀")
    ]
    source = text.encode("utf-16-le")
    tokens = [
        source[r["start"] * 2 : r["end"] * 2].decode("utf-16-le")
        for _, m in markers(midi)
        for r in m.get("ranges", [])
    ]
    assert tokens == ["w1", "w3"]


@pytest.mark.parametrize("broken", ["w0 8", "8 w0", "w0 8 & w5"])
def test_conflicting_whole_bar_rest_does_not_extend_playback(actions, broken):
    text = f"4/4\nw1 | {broken} | w3 |"
    actual, midi, _ = generate(actions, text)
    assert [(r.measure, r.lane) for r in actual.muted_lanes] == [(2, 1)]
    assert [tick for tick, m in markers(midi) if m["kind"] == "measure"] == [
        0,
        4 * midi.ticks_per_beat,
        8 * midi.ticks_per_beat,
    ]


@pytest.mark.parametrize(("target", "muted"), [("w0", [2, 3]), ("w2", [2])])
def test_slide_after_muted_bar_still_validates_its_target(actions, target, muted):
    text = f"4/4\nw1 | 8 | ^lh {target} | w3 |"
    result, midi, _ = generate(actions, text)
    assert [r.measure for r in result.muted_lanes] == muted
    expected = "4/4\nw1 | w0 | " + target + " | w3 |"
    _, reference, _ = generate(actions, expected, False)
    assert notes(midi) == notes(reference)


@pytest.mark.parametrize("meter,quarters", [("3/8", 1.5), ("6/8", 3)])
def test_dangling_mark_on_whole_bar_rest_uses_current_meter(actions, meter, quarters):
    text = f"{meter}\nq1 | w0 ^lh"
    result, midi, _ = generate(actions, text)
    assert [(r.measure, r.lane) for r in result.muted_lanes] == [(2, 1)]
    visits = [m for _, m in markers(midi) if m["kind"] == "measure"]
    assert visits[-1]["end_tick"] == 2 * quarters * midi.ticks_per_beat


@pytest.mark.parametrize("setting", ["instrument=erhu", "instrument=INVALID"])
def test_inline_instrument_is_not_silently_repaired(actions, setting):
    text = f"4/4\nw1 | 2 {setting} 3 | w2 |"
    with pytest.raises(JianpuValidationError):
        generate(actions, text)
