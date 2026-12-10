from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.rekey import rekey_text
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure
from score_trans.services.render.engraving.geometry import (
    grace_layout,
    mark_layouts,
    measure_event_layout,
    pitch_layouts,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_jianpu_svg, render_score_svg


def test_before_and_after_grace_text_roundtrip_preserves_independent_pitches() -> None:
    for token, position in (("^q{2,#3,4'}", "before"), ("^h{2,#3,4'}", "after")):
        score = parse_jianpu_score(f"1=C\n4/4\n{token} 1 0 0 0 |")
        event = score.measures[0].events[0]

        assert event.grace_position == position
        assert [(pitch.degree, pitch.octave) for pitch in event.grace_pitches] == [
            (2, 0),
            (3, 0),
            (4, 1),
        ]
        assert event.grace_pitches[1].accidental_text == "#"
        assert event.start == 0
        assert event.duration == 1
        assert token in score_to_jianpu_text(score)


@pytest.mark.parametrize("token", ("^q{}", "^q{2,,3}", "^h{}"))
def test_empty_grace_groups_are_rejected(token: str) -> None:
    with pytest.raises(ValueError, match="倚音不能为空"):
        parse_jianpu_score(f"1=C\n4/4\n{token} 1 0 0 0 |")


def test_grace_requires_a_principal_note() -> None:
    with pytest.raises(ValueError, match="倚音标记后必须跟随"):
        parse_jianpu_score("1=C\n4/4\n^q{2} 0 0 0 0 |")
    with pytest.raises(ValueError, match="倚音标记后必须跟随"):
        parse_jianpu_score("1=C\n4/4\n^q{2} |")


def test_grace_musicxml_uses_standard_attributes_and_roundtrips() -> None:
    for position, attribute in (
        ("before", "steal-time-following"),
        ("after", "steal-time-previous"),
    ):
        token = "q" if position == "before" else "h"
        source = f"1=C\n4/4\n^{token}{{2,#3}} 1 0 0 0 |"
        xml = jianpu_to_musicxml(source)
        root = ET.fromstring(xml)
        grace_notes = [
            note for note in root.iter("note") if note.find("grace") is not None
        ]

        assert len(grace_notes) == 2
        assert all(note.find("duration") is None for note in grace_notes)
        assert all(
            note.find("type") is not None and note.find("type").text == "16th"
            for note in grace_notes
        )
        assert all(note.find("grace").get(attribute) == "25" for note in grace_notes)
        assert [beam.get("number") for beam in grace_notes[0].findall("beam")] == [
            "1",
            "2",
        ]

        restored = musicxml_to_scores(xml)[0].measures[0].events[0]
        assert restored.grace_position == position
        assert [pitch.degree for pitch in restored.grace_pitches] == [2, 3]
        assert restored.start == 0
        assert restored.duration == 1


def test_zero_duration_musicxml_grace_does_not_shift_the_voice_cursor() -> None:
    xml = """<?xml version='1.0' encoding='UTF-8'?>
<score-partwise version='4.0'><part-list><score-part id='P1'><part-name>P</part-name></score-part></part-list>
<part id='P1'><measure number='1'><attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
<note><grace steal-time-following='25'/><pitch><step>D</step><octave>4</octave></pitch><type>16th</type></note>
<note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
<note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
</measure></part></score-partwise>"""
    events = musicxml_to_scores(xml)[0].measures[0].events

    assert [event.start for event in events] == [Fraction(0), Fraction(1)]
    assert [event.duration for event in events] == [Fraction(1), Fraction(1)]
    assert [pitch.degree for pitch in events[0].grace_pitches] == [2]


def test_grace_text_is_transposed_with_the_principal_note() -> None:
    previous = "1=C\n4/4\n^q{2,3} 1 0 0 0 |"
    current = "1=D\n4/4\n^q{2,3} 1 0 0 0 |"
    result = rekey_text(current, previous)

    assert result.skip_reason is None
    assert "^q{1,2}" in result.text
    reparsed = parse_jianpu_score(result.text)
    assert [pitch.degree for pitch in reparsed.measures[0].events[0].grace_pitches] == [
        1,
        2,
    ]


@pytest.mark.parametrize("position", ("before", "after"))
def test_grace_layout_places_a_shared_beam_and_a_short_hook_next_to_the_host(
    position: str,
) -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        grace_pitches=[JianpuPitch(2, octave=-2), JianpuPitch(3, octave=1)],
        grace_position=position,
    )
    style = PublicationStyle()
    layout = grace_layout(event, style)
    assert layout is not None
    main_row = pitch_layouts(event, style)[0]

    assert len(layout.notes) == 2
    assert layout.style.note_size == pytest.approx(style.note_size * 0.7)
    beam = layout.rhythm_box
    assert beam.width > 0
    assert beam.bottom < min(
        layout.baseline + dot.top for dot in layout.notes[0].row.octave_boxes
    )
    assert (
        max(beam.bottom, layout.baseline + layout.notes[0].row.octave_boxes[-1].bottom)
        < main_row.note_box.top
    )
    start, first_control, second_control, end = layout.connector_points
    nearest = layout.notes[-1] if position == "before" else layout.notes[0]
    assert start[0] == pytest.approx(layout.offset_x + nearest.x)
    assert first_control[0] == start[0]
    assert second_control[1] == end[1]
    assert start[1] < first_control[1] < end[1]
    if position == "before":
        assert start[0] < end[0] < main_row.note_box.left
    else:
        assert start[0] > end[0] > main_row.note_box.right
    measured = measure_event_layout(event, style)
    assert any(part.role == "grace" for part in measured.parts)


def test_grace_svg_contains_numbered_notes_rhythm_lines_and_connectors() -> None:
    svg = render_jianpu_svg("1=C\n4/4\n^q{2,#3} 1 ^h{4'} 3 0 0 |")

    assert svg.count('class="grace-notes"') == 2
    assert svg.count('class="duration-line grace-rhythm-line"') == 2
    assert svg.count('class="grace-connector"') == 2
    assert " C " in svg
    assert 'data-grace-position="before"' in svg
    assert 'data-grace-position="after"' in svg
    assert "□" not in svg


def test_marcato_is_distinct_from_accent_and_uses_strong_accent_xml() -> None:
    score = parse_jianpu_score("1=C\n4/4\n^bz 1 0 0 0 |")
    event = score.measures[0].events[0]
    assert event.articulations == ["marcato"]

    xml = jianpu_to_musicxml("1=C\n4/4\n^bz 1 0 0 0 |")
    assert "<strong-accent" in xml
    restored = musicxml_to_scores(xml)[0].measures[0].events[0]
    assert restored.articulations == ["marcato"]
    svg = render_score_svg(score)
    assert "\ue4ac" in svg


def test_reverse_arpeggio_has_a_down_arrow_and_standard_xml_direction() -> None:
    source = "1=C\n4/4\ninstrument=guzheng\n^pyx [3+5+7] 0 0 0 |"
    score = parse_jianpu_score(source)
    event = score.measures[0].events[0]
    assert event.technical == ["reverse-arpeggio"]

    style = PublicationStyle()
    layout = grace_layout(event, style)  # No grace on an arpeggio control.
    assert layout is None
    svg = render_score_svg(score)
    assert 'data-mark="reverse-arpeggio"' in svg
    assert "L 0" in svg

    xml = jianpu_to_musicxml(source)
    assert '<arpeggiate direction="down"' in xml
    restored = musicxml_to_scores(xml)[0].measures[0].events[0]
    assert restored.technical == ["reverse-arpeggio"]


def test_long_trill_text_and_musicxml_preserve_the_actual_start_and_stop() -> None:
    source = "1=C\n4/4\n^rl 1 2 ^re 3 0 |"
    score = parse_jianpu_score(source)
    events = score.measures[0].events
    assert events[0].trill_start
    assert events[0].articulations == ["trill-mark"]
    assert events[2].trill_stop
    assert "^rl 1 2 ^re 3" in score_to_jianpu_text(score)

    xml = jianpu_to_musicxml(source)
    root = ET.fromstring(xml)
    wavy = list(root.iter("wavy-line"))
    assert [line.get("type") for line in wavy] == ["start", "stop"]
    restored = musicxml_to_scores(xml)[0].measures[0].events
    assert restored[0].trill_start
    assert restored[2].trill_stop


def test_long_trill_svg_is_a_real_multi_segment_wavy_spanner() -> None:
    svg = render_jianpu_svg("1=C\n4/4\n^rl 1 2 ^re 3 0 |")
    root = ET.fromstring(svg)
    wavy = next(
        node for node in root.iter() if node.attrib.get("data-span-kind") == "trill"
    )

    assert "trill-wavy" in wavy.attrib["class"]
    assert wavy.attrib["d"].count("q") >= 2
    assert float(wavy.attrib["data-bbox"].split()[2]) > 20
    assert 'data-mark="trill-mark"' in svg


def test_long_trill_continues_across_forced_systems_without_text_tildes() -> None:
    first = Event(
        kind="note",
        duration=Fraction(4),
        pitches=[JianpuPitch(1)],
        trill_start=True,
        articulations=["trill-mark"],
    )
    last = Event(
        kind="note",
        duration=Fraction(4),
        pitches=[JianpuPitch(3)],
        trill_stop=True,
    )
    score = JianpuScore(
        measures=[
            Measure("1", duration=Fraction(4), events=[first]),
            Measure("2", duration=Fraction(4), events=[last], new_system=True),
        ]
    )
    root = ET.fromstring(render_score_svg(score))
    waves = [
        node for node in root.iter() if node.attrib.get("data-span-kind") == "trill"
    ]

    assert len(waves) == 2
    assert {node.attrib.get("data-continuation") for node in waves} == {"end", "start"}
    assert all("~" not in (node.text or "") for node in root.iter())


def _absolute_box(node: ET.Element) -> tuple[float, float, float, float]:
    return tuple(float(value) for value in node.attrib["data-bbox"].split())


def test_micro_staccato_places_triangles_below_the_slur() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        articulations=["staccato"],
        slur_start=True,
    )
    second = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(2)],
        articulations=["staccato"],
        slur_stop=True,
    )
    score = JianpuScore(
        measures=[Measure("1", duration=Fraction(4), events=[first, second])]
    )
    root = ET.fromstring(render_score_svg(score))
    slur = next(
        node for node in root.iter() if node.attrib.get("data-span-kind") == "slur"
    )
    triangles = [
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and node.attrib.get("data-mark") == "staccato"
    ]
    slur_box = _absolute_box(slur)

    assert len(triangles) == 2
    assert all(
        _absolute_box(mark)[1] >= slur_box[1] + slur_box[3] - 0.01 for mark in triangles
    )


def test_technical_marks_and_endpoint_trill_stay_above_the_slur() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        articulations=["staccato"],
        technical=["down-bow"],
        slur_start=True,
    )
    second = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(2)],
        slur_stop=True,
    )
    score = JianpuScore(
        measures=[Measure("1", duration=Fraction(4), events=[first, second])]
    )
    root = ET.fromstring(render_score_svg(score))
    slur = next(
        node for node in root.iter() if node.attrib.get("data-span-kind") == "slur"
    )
    bow = next(
        node for node in root.iter() if node.attrib.get("data-mark") == "down-bow"
    )
    slur_box = _absolute_box(slur)
    bow_box = _absolute_box(bow)

    assert bow_box[1] + bow_box[3] <= slur_box[1] + 0.01


def test_ruan_and_guzheng_string_sweeps_use_instrument_specific_directions() -> None:
    paths = {}
    for profile in ("ruan", "guzheng"):
        svg = render_jianpu_svg(f"1=C\n4/4\ninstrument={profile}\n^sx 3 0 0 0 |")
        root = ET.fromstring(svg)
        group = next(
            node
            for node in root.iter()
            if node.attrib.get("data-mark") == "string-sweep"
            and "performance-mark" in node.attrib.get("class", "").split()
        )
        paths[profile] = next(
            node for node in group.iter() if node.tag.endswith("path")
        ).attrib["d"]

    assert paths["ruan"] != paths["guzheng"]
    assert "M -11 -6 L -5 4" in paths["ruan"]
    assert "M 0 -6 L 6 4" in paths["ruan"]
    assert "V 12" in paths["guzheng"]
    assert paths["guzheng"].count("H 0") == 3


def test_guzheng_string_sweep_covers_the_actual_chord_height() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1), JianpuPitch(3), JianpuPitch(5), JianpuPitch(7)],
        technical=["string-sweep"],
    )
    style = PublicationStyle()
    rows = pitch_layouts(event, style)
    layout = next(
        item for item in mark_layouts(event, style) if item.mark_id == "string-sweep"
    )

    assert layout.content_height is not None
    assert layout.ink_box.top <= min(row.note_box.top for row in rows) + 0.01
    assert layout.ink_box.bottom >= max(row.note_box.bottom for row in rows) - 0.01


def test_reverse_arpeggio_uses_the_same_dynamic_chord_coverage() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1), JianpuPitch(3), JianpuPitch(5), JianpuPitch(7)],
        technical=["reverse-arpeggio"],
    )
    style = PublicationStyle()
    rows = pitch_layouts(event, style)
    layout = next(
        item
        for item in mark_layouts(event, style)
        if item.mark_id == "reverse-arpeggio"
    )

    assert layout.ink_box.top <= min(row.note_box.top for row in rows) + 0.01
    assert layout.ink_box.bottom >= max(row.note_box.bottom for row in rows) - 0.01


def test_legacy_ornament_note_requires_explicit_grace_pitch_migration() -> None:
    with pytest.raises(ValueError, match=r"旧 \^zy.*\^q\{2\}"):
        parse_jianpu_score("1=C\n4/4\n^zy 1 0 0 0 |")
