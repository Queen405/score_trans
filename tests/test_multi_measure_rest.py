from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import mido
import pytest
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_text
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.services.export.export_service import ExportService
from score_trans.services.render.main import render_scores_a4_publication_pages
from score_trans.services.render.options import A4LayoutOptions


@pytest.mark.parametrize(
    ("denominator", "units", "note_type"), [(4, 6, "half"), (8, 3, "quarter")]
)
def test_musicxml_measure_rest_renders_beat_zeros_without_dots(
    denominator: int, units: int, note_type: str
) -> None:
    xml = f"""<score-partwise><part id="P1"><measure number="1">
        <attributes><divisions>2</divisions>
          <time><beats>3</beats><beat-type>{denominator}</beat-type></time>
        </attributes>
        <note><rest measure="yes"/><duration>{units}</duration>
          <type>{note_type}</type><dot/></note>
    </measure></part></score-partwise>"""
    scores = musicxml_to_scores(xml)
    event = scores[0].measures[0].events[0]
    assert event.measure_rest and event.dotted == 1
    page = render_scores_a4_publication_pages(scores)[0]
    root = ET.fromstring(page.svg)
    classes = [node.get("class") for node in root.iter()]
    assert "multi-rest-bar" not in classes
    assert classes.count("note") == 3
    assert "rhythm-dot" not in classes
    assert int(root.attrib["data-playback-end-tick"]) == units * 240
    assert event.dotted == 1
    assert not page.scene.geometry_issues


@pytest.mark.parametrize(("token", "label"), [("w0 |*2", "2"), ("w0 |*41", "41")])
def test_rest_bar_follows_measure_width(token: str, label: str) -> None:
    scores = parse_jianpu_scores(f"4/4\nw1 | {token} w2 | w3 | w4 | w5 |")
    widths = []
    for columns in (6, 3):
        page = render_scores_a4_publication_pages(
            scores, layout=A4LayoutOptions(measures_per_system=columns)
        )[0]
        root = ET.fromstring(page.svg)
        edges = [
            float(n.attrib["x1"]) for n in root.iter() if n.get("class") == "measure"
        ]
        (bar,) = [n for n in root.iter() if n.get("class") == "multi-rest-bar"]
        (count,) = [n for n in root.iter() if n.get("class") == "multi-rest-count"]
        assert count.get("aria-label") == label
        left, right = float(bar.attrib["x1"]), float(bar.attrib["x2"])
        assert edges[0] < left < right < edges[1]
        assert right - left > 0.8 * (edges[1] - edges[0])
        assert (left + right) / 2 == pytest.approx((edges[0] + edges[1]) / 2, abs=0.01)
        x, _, width, _ = map(float, count.attrib["data-bbox"].split())
        center = (left + right) / 2 * page.scene.coordinate_scale
        assert x + width / 2 == pytest.approx(center, abs=1)
        assert not [
            i for i in page.scene.geometry_issues if "multi-rest-bar" in i["classes"]
        ]
        widths.append(right - left)
    assert widths[1] > widths[0] * 1.5


def test_single_rest_preserves_other_voice_and_source_mapping() -> None:
    scores = parse_jianpu_scores("4/4\n1 2 3 4 & \\p w0 |")
    rest = scores[0].measures[0].events[-1]
    rest.source_ids = ["rest-id"]
    page = render_scores_a4_publication_pages(scores)[0]
    nodes = list(ET.fromstring(page.svg).iter())
    (anchor,) = [n for n in nodes if n.get("data-note-token") == "w0"]
    assert anchor.get("data-source-id") == "rest-id"
    assert any(n.get("class") == "dynamic" for n in anchor.iter())
    assert sum(n.get("class") == "dynamic" for n in nodes) == 1
    assert sum(n.get("aria-label") == "0" for n in nodes) == 4
    assert not any(n.get("class") == "multi-rest-bar" for n in nodes)
    assert sum("playback-note" in n.get("class", "") for n in nodes) == 4
    assert [box.index for box in page.scene.measure_boxes] == [0]
    assert not page.scene.geometry_issues


def test_rest_zeros_clear_repeat_dots_and_terminal_strokes() -> None:
    scores = parse_jianpu_scores("4/4\n|: w0 :| w0 |")
    page = render_scores_a4_publication_pages(scores)[0]
    nodes = list(ET.fromstring(page.svg).iter())
    zeros = [n for n in nodes if n.get("class") == "note"]
    assert len(zeros) == 8
    positions = [
        float(n.attrib["data-bbox"].split()[0]) / page.scene.coordinate_scale
        for n in zeros
    ]
    dots = [float(n.attrib["cx"]) for n in nodes if n.get("class") == "repeat-dot"]
    assert min(dots) < positions[0] < positions[3] < max(dots)
    terminal = [
        float(n.attrib["x1"]) for n in nodes if "terminal-barline" in n.get("class", "")
    ]
    assert positions[7] < min(terminal)
    assert not page.scene.geometry_issues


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
    assert "w0 |*2" in flattened
    assert "w0 & w0" not in flattened
    assert flattened.count("w0 |*2") == 2
    page = render_scores_a4_publication_pages(parsed)[0]
    assert page.svg.count('<line class="multi-rest-bar"') == 2
