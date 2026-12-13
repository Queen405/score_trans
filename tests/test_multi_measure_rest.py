from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import mido
import pytest
from score_trans.domain.parse.diagnostics import validate_jianpu_text
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.services.export.export_service import ExportService
from score_trans.services.render.main import render_scores_a4_publication_pages


def _source_xml(meter: str = "4/4", span: int = 8) -> str:
    beats, unit = map(int, meter.split("/"))
    divisions = 8
    duration = beats * 4 * divisions // unit
    attrs = (
        f"<divisions>{divisions}</divisions><time><beats>{beats}</beats>"
        f"<beat-type>{unit}</beat-type></time><measure-style>"
        f"<multiple-rest>{span}</multiple-rest></measure-style>"
    )
    bars = "".join(
        f'<measure number="{number}">'
        + (f"<attributes>{attrs}</attributes>" if number == 1 else "")
        + f'<note print-object="no"><rest measure="yes"/><duration>{duration}</duration></note></measure>'
        for number in range(1, span + 1)
    )
    return (
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>Flute</part-name></score-part></part-list><part id="P1">'
        + bars
        + f'<measure number="{span + 1}"><note><pitch><step>C</step><octave>4</octave>'
        f"</pitch><duration>{duration}</duration></note></measure></part></score-partwise>"
    )


@pytest.mark.parametrize(
    ("meter", "rest_quarters"), [("4/4", 32), ("3/4", 24), ("6/8", 24)]
)
def test_multiple_rest_round_trip_keeps_notation_numbering_and_midi(
    meter: str, rest_quarters: int, tmp_path: Path
) -> None:
    source = _source_xml(meter)
    converted = scores_to_jianpu_text(musicxml_to_scores(source))
    assert "w0 |*8" in converted
    assert validate_jianpu_text(converted, check_measure_durations=True) == []
    parsed = parse_jianpu_scores(converted)
    assert [m.display_number for m in parsed[0].measures] == list(range(1, 10))
    assert sum(m.duration for m in parsed[0].measures[:8]) == rest_quarters

    publication = render_scores_a4_publication_pages(parsed)[0]
    assert [
        node.text
        for node in publication.scene.nodes
        if node.attrs.get("class") == "multi-rest-count"
    ] == ["8"]
    assert (
        sum(
            node.attrs.get("class") == "multi-rest-cap"
            for node in publication.scene.nodes
        )
        == 2
    )
    svg = ET.fromstring(publication.svg)
    assert all(
        line.get("stroke") == "#171717"
        for line in svg.iter("{http://www.w3.org/2000/svg}line")
        if line.get("class") in {"multi-rest-bar", "multi-rest-cap"}
    )
    assert [
        node.text
        for node in publication.scene.nodes
        if node.attrs.get("class") == "measure-no"
    ] == ["1", "9"]
    assert {box.index for box in publication.scene.measure_boxes} == {8}
    assert publication.measure_ranges[0].end_measure_number == 9

    midi = mido.MidiFile(
        ExportService().export_midi_scores(parsed, tmp_path / "score.mid")
    )
    tick = 0
    for message in mido.merge_tracks(midi.tracks):
        tick += message.time
        if message.type == "note_on" and message.velocity:
            break
    else:
        pytest.fail("expected the note following the multi-measure rest")
    assert tick == rest_quarters * midi.ticks_per_beat

    exported = scores_to_musicxml(parsed)
    root = ET.fromstring(exported)
    assert root.findtext("./part/measure/attributes/measure-style/multiple-rest") == "8"
    assert len(root.findall("./part/measure/note/rest")) == 8
    assert "w0 |*8" in scores_to_jianpu_text(musicxml_to_scores(exported))


@pytest.mark.parametrize(
    "change",
    [
        "<attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>",
        "<attributes><key><fifths>2</fifths></key></attributes>",
        '<barline location="left"><repeat direction="forward"/></barline>',
        "<note><pitch><step>D</step><octave>4</octave></pitch><duration>8</duration></note>",
    ],
)
def test_import_leaves_unsafe_groups_uncompressed(change: str) -> None:
    source = _source_xml().replace(
        '<measure number="2">', '<measure number="2">' + change
    )
    converted = musicxml_to_scores(source, target_key="auto")
    assert converted[0].measures[0].multi_rest_count == 1
    assert len(converted[0].measures) == 9


def test_adjacent_multiple_rests_keep_outer_repeat_boundaries() -> None:
    root = ET.fromstring(_source_xml(span=15))
    bars = root.findall("./part/measure")
    bars[0].find("attributes/measure-style/multiple-rest").text = "7"
    bars[6].append(
        ET.fromstring(
            '<barline location="right"><bar-style>heavy-light</bar-style></barline>'
        )
    )
    bars[7].insert(
        0,
        ET.fromstring(
            "<attributes><measure-style><multiple-rest>8</multiple-rest>"
            "</measure-style></attributes>"
        ),
    )
    bars[7].insert(
        0,
        ET.fromstring(
            '<barline location="left"><bar-style>heavy-light</bar-style>'
            '<repeat direction="forward"/></barline>'
        ),
    )
    bars[14].append(
        ET.fromstring(
            '<barline location="right"><bar-style>light-heavy</bar-style>'
            '<repeat direction="backward" times="3"/></barline>'
        )
    )

    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    text = scores_to_jianpu_text(scores)
    assert "w0 |*7 |:" in text
    assert "|*8" not in text
    parsed = parse_jianpu_scores(text)[0].measures
    assert len(parsed) == 16
    assert parsed[7].repeat_start
    assert parsed[14].repeat_end and parsed[14].repeat_count == 3
    assert all(
        m.events[0].measure_rest and not m.events[0].hidden for m in parsed[7:15]
    )


@pytest.mark.parametrize(
    "body", ["1 |*8", "w0 & 1 |*8", "w0 |*1", "w0 |*1001", "w0 |*8 :|"]
)
def test_invalid_multi_rest_syntax(body: str) -> None:
    assert validate_jianpu_text("4/4\n" + body)


@pytest.mark.parametrize("repeat", ["*2", ":|"])
def test_repeat_after_declaration_does_not_attach_to_a_rest_group(repeat: str) -> None:
    assert validate_jianpu_text(f"4/4\nw0 |*8 1=G {repeat}")


def test_import_does_not_hide_playback_jump_at_group_start() -> None:
    source = _source_xml().replace(
        '<measure number="1">', '<measure number="1"><sound dacapo="yes"/>'
    )
    assert "|*8" not in scores_to_jianpu_text(musicxml_to_scores(source))


def test_unmarked_rests_and_unsynchronized_parts() -> None:
    plain = _source_xml().replace(
        "<measure-style><multiple-rest>8</multiple-rest></measure-style>", ""
    )
    assert "|*8" not in scores_to_jianpu_text(musicxml_to_scores(plain))
    mismatched = '// @part 1 name="A"\nw0 |*2\n// @part 2 name="B"\nw0 | w0 |'
    assert any(
        "各声部须在相同小节" in d.message for d in validate_jianpu_text(mismatched)
    )


def test_shared_multi_rest_across_parts() -> None:
    text = (
        '// @part 1 name="A"\n4/4\nw0 & w0 |*2\nw1 |\n'
        '// @part 2 name="B"\n4/4\nw0 |*2\nw3 |'
    )
    parsed = parse_jianpu_scores(text)
    assert [len(part.measures) for part in parsed] == [3, 3]
    assert [len(m.events) for m in parsed[0].measures[:2]] == [2, 2]
    exported = scores_to_musicxml(parsed)
    assert exported.count("<multiple-rest>2</multiple-rest>") == 2
    converted = scores_to_jianpu_text(musicxml_to_scores(exported))
    assert "w0 & w0 |*2" in converted
    assert converted.count("|*2") == 2
    flattened = scores_to_jianpu_text(
        musicxml_to_scores(exported), polyphony_mode="flatten"
    )
    assert "w0 & w0 |*2" not in flattened
    assert flattened.count("w0 |*2") == 2
    page = render_scores_a4_publication_pages(parsed)[0]
    assert page.svg.count('<line class="multi-rest-bar"') == 2
