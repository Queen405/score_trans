from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest
from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.transpose.rekey import rekey_text
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure
from score_trans.services.render.engraving.geometry import measure_event_layout
from score_trans.services.render.engraving.grace_layout import grace_layout
from score_trans.services.render.engraving.mark_layout import mark_layouts
from score_trans.services.render.engraving.pitch_layout import pitch_layouts
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_jianpu_svg, render_score_svg


def test_before_and_after_grace_text_roundtrip_preserves_independent_pitches() -> None:
    for token, position in (("^q{2,#3,4'}", "before"), ("^h{2,#3,4'}", "after")):
        score = parse_jianpu_score(f"1=C\n4/4\n{token} 1 0 0 0 |")
        event = score.measures[0].events[0]

        pitches = event.grace_before if position == "before" else event.grace_after
        assert not (event.grace_after if position == "before" else event.grace_before)
        assert [(pitch.degree, pitch.octave) for pitch in pitches] == [
            (2, 0),
            (3, 0),
            (4, 1),
        ]
        assert pitches[1].accidental_text == "#"
        assert event.start == 0
        assert event.duration == 1
        assert token in score_to_jianpu_text(score)


@pytest.mark.parametrize("token", ("^q{}", "^q{,3}", "^h{}", "^h{,}", "^q{2，，3}"))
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
        pitches = (
            restored.grace_before if position == "before" else restored.grace_after
        )
        assert [pitch.degree for pitch in pitches] == [2, 3]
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
    assert [pitch.degree for pitch in events[0].grace_before] == [2]


def test_grace_text_is_transposed_with_the_principal_note() -> None:
    previous = "1=C\n4/4\n^q{2,3} 1 0 0 0 |"
    current = "1=D\n4/4\n^q{2,3} 1 0 0 0 |"
    result = rekey_text(current, previous)

    assert result.skip_reason is None
    assert "^q{1,2}" in result.text
    reparsed = parse_jianpu_score(result.text)
    assert [pitch.degree for pitch in reparsed.measures[0].events[0].grace_before] == [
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
        **{f"grace_{position}": [JianpuPitch(2, octave=-2), JianpuPitch(3, octave=1)]},
    )
    style = PublicationStyle()
    layout = grace_layout(event, style, position)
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


@pytest.mark.parametrize(
    ("token", "mark_id", "direction"),
    [
        ("^py", "arpeggio", None),
        ("^pys", "ascending-arpeggio", "up"),
        ("^pyx", "reverse-arpeggio", "down"),
    ],
)
def test_arpeggio_directions_round_trip_through_jianpu_and_musicxml(
    token: str, mark_id: str, direction: str | None
) -> None:
    source = f"1=C\n4/4\n{token} [3+5+7] 0 0 0 |"
    score = parse_jianpu_score(source)
    event = score.measures[0].events[0]
    assert event.technical == [mark_id]

    svg = ET.fromstring(render_score_svg(score))
    group = next(
        node for node in svg.iter() if node.get("class") == "performance-mark technical"
    )
    assert group.get("data-mark") == mark_id
    path = group[0].attrib["d"]
    contours = path.split("M")[1:]
    assert len(contours) > 1
    wave = BoundsPen(None)
    terminal = BoundsPen(None)
    parse_path("M" + contours[0], wave)
    parse_path("M" + contours[-1], terminal)
    assert wave.bounds is not None and terminal.bounds is not None
    wave_width = wave.bounds[2] - wave.bounds[0]
    terminal_width = terminal.bounds[2] - terminal.bounds[0]
    if direction:
        assert terminal_width > wave_width
        assert (terminal.bounds[1] < wave.bounds[1]) == (direction == "up")
    else:
        assert terminal_width == pytest.approx(wave_width)

    xml = jianpu_to_musicxml(source)
    arpeggiate = ET.fromstring(xml).find(".//arpeggiate")
    assert arpeggiate is not None
    assert arpeggiate.get("direction") == direction
    restored = musicxml_to_scores(xml)[0]
    assert restored.measures[0].events[0].technical == [mark_id]
    assert token in score_to_jianpu_text(restored).split()


def test_explicit_arpeggio_on_chord_member_replaces_undirected_wave() -> None:
    root = ET.fromstring(jianpu_to_musicxml("1=C\n4/4\n^py [3+5+7] 0 0 0 |"))
    chord_member = next(
        note for note in root.findall(".//note") if note.find("chord") is not None
    )
    ET.SubElement(
        ET.SubElement(chord_member, "notations"), "arpeggiate", {"direction": "up"}
    )
    score = musicxml_to_scores(ET.tostring(root, encoding="unicode"))[0]
    assert score.measures[0].events[0].technical == ["ascending-arpeggio"]
    assert "^pys " in score_to_jianpu_text(score)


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
    outline = wavy.attrib["d"]
    assert outline.count("M") == outline.count("Z") >= 2
    assert wavy.get("fill") == "#171717"
    assert wavy.get("stroke") == "none"
    pen = BoundsPen(None)
    parse_path(outline, pen)
    assert pen.bounds is not None
    left, top, right, bottom = pen.bounds
    bbox = [float(value) for value in wavy.attrib["data-bbox"].split()]
    assert bbox == pytest.approx((left, top, right - left, bottom - top), abs=0.002)
    assert bbox[2] > 20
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


def test_micro_staccato_centers_both_triangles_above_slur_endpoints() -> None:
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
    first_box, second_box = sorted(_absolute_box(mark) for mark in triangles)
    left, top, width, _ = slur_box
    for box, endpoint in ((first_box, left), (second_box, left + width)):
        x, y, w, h = box
        assert abs(x + w / 2 - endpoint) < 0.1
        assert y + h < top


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


def _xml_grace_score(body: str) -> str:
    return (
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>Piano</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>1</divisions>'
        "<time><beats>2</beats><beat-type>4</beat-type></time></attributes>"
        + body
        + "</measure></part></score-partwise>"
    )


def _xml_note(
    step: str,
    *,
    voice: int = 1,
    staff: int = 1,
    duration: int = 1,
    grace: str | None = None,
) -> str:
    time = f"<duration>{duration}</duration>" if grace is None else f"<grace {grace}/>"
    # MusicXML grace element precedes pitch; ordinary duration follows pitch.
    pitch = f"<pitch><step>{step}</step><octave>4</octave></pitch>"
    content = pitch + time if grace is None else time + pitch
    return f"<note>{content}<voice>{voice}</voice><staff>{staff}</staff></note>"


def test_musicxml_after_grace_belongs_to_previous_principal_and_preserves_before() -> (
    None
):
    xml = _xml_grace_score(
        _xml_note("D", grace='steal-time-following="25"')
        + _xml_note("C")
        + _xml_note("F", grace='steal-time-previous="25"')
        + _xml_note("G", grace='steal-time-previous="25"')
        + _xml_note("E")
    )
    score = musicxml_to_scores(xml)[0]
    first, second = score.measures[0].events
    assert [p.degree for p in first.grace_before] == [2]
    assert [p.degree for p in first.grace_after] == [4, 5]
    assert not second.grace_before and not second.grace_after
    assert [e.start for e in (first, second)] == [0, 1]
    text = score_to_jianpu_text(score)
    assert "^q{2} ^h{4,5} 1 3" in text
    parsed = parse_jianpu_score(text)
    event = parsed.measures[0].events[0]
    assert [p.degree for p in event.grace_before] == [2]
    assert [p.degree for p in event.grace_after] == [4, 5]


@pytest.mark.parametrize("second_staff", [1, 2])
def test_musicxml_grace_never_crosses_voice_or_staff(second_staff: int) -> None:
    xml = _xml_grace_score(
        _xml_note("C", duration=2)
        + _xml_note("D", grace='steal-time-previous="25"')
        + "<backup><duration>2</duration></backup>"
        + _xml_note("F", voice=2, staff=second_staff, grace='slash="yes"')
        + _xml_note("E", voice=2, staff=second_staff, duration=2)
    )
    events = [
        e
        for score in musicxml_to_scores(xml)
        for m in score.measures
        for e in m.events
        if e.kind == "note"
    ]
    first, second = sorted(events, key=lambda e: e.pitches[0].degree)
    assert [p.degree for p in first.grace_after] == [2]
    assert [p.degree for p in second.grace_before] == [4]
    assert not first.grace_before and not second.grace_after


def test_both_grace_groups_export_in_musicxml_temporal_order_and_render() -> None:
    text = "1=C\n2/4\n^q{2} ^h{4,5} 1 3 |"
    xml = jianpu_to_musicxml(text)
    notes = list(ET.fromstring(xml).iter("note"))
    assert [n.findtext("pitch/step") for n in notes] == ["D", "C", "F", "G", "E"]
    restored = musicxml_to_scores(xml)[0].measures[0].events[0]
    assert [p.degree for p in restored.grace_before] == [2]
    assert [p.degree for p in restored.grace_after] == [4, 5]
    svg = render_jianpu_svg(text)
    assert svg.count('class="grace-notes"') == 2
    assert 'data-grace-position="before"' in svg
    assert 'data-grace-position="after"' in svg
    with pytest.raises(ValueError, match="同侧倚音"):
        parse_jianpu_score("1=C\n2/4\n^q{2} ^q{3} 1 3 |")


def test_combined_grace_groups_on_internal_tuplet_note_roundtrip() -> None:
    text = "1=C\n2/4\n$1 ^q{2} ^h{3} 4 5$ 0 |"
    score = parse_jianpu_score(text)
    event = score.measures[0].events[1]
    assert [p.degree for p in event.grace_before] == [2]
    assert [p.degree for p in event.grace_after] == [3]
    assert event.start == Fraction(1, 3)
    assert event.duration == Fraction(1, 3)
    assert "$1 ^q{2} ^h{3} 4 5$" in score_to_jianpu_text(score)
    restored = musicxml_to_scores(jianpu_to_musicxml(text))[0].measures[0].events[1]
    assert [p.degree for p in restored.grace_before] == [2]
    assert [p.degree for p in restored.grace_after] == [3]
    assert restored.start == Fraction(1, 3)


def test_rekey_preserves_both_grace_groups() -> None:
    source = "1=C\n2/4\n^q{2} ^h{3} 4 5 |"
    result = rekey_text(source.replace("1=C", "1=D"), source)
    assert "^q{1} ^h{2}" in result.text


def test_musicxml_trailing_group_inherits_direction_for_unmarked_members() -> None:
    xml = _xml_grace_score(
        _xml_note("C")
        + _xml_note("D", grace='steal-time-previous="25"')
        + _xml_note("F", grace="")
        + _xml_note("E")
    )
    first, second = musicxml_to_scores(xml)[0].measures[0].events
    assert [p.degree for p in first.grace_after] == [2, 4]
    assert not second.grace_before and not second.grace_after


def test_tuplet_principal_source_anchor_skips_equal_grace_pitch() -> None:
    from score_trans.domain.write.jianpu_text import scores_to_jianpu_document

    score = parse_jianpu_score("1=C\n2/4\n$1 ^q{2} ^h{2} 2 3$ 0 |")
    event = score.measures[0].events[1]
    event.pitches[0].source_id = "principal-2"
    document = scores_to_jianpu_document([score])
    anchor = next(a for a in document.anchors if a.source_id == "principal-2")
    expected = document.text.index("^h{2} 2") + len("^h{2} ")
    assert anchor.start_utf16 == expected
    assert anchor.end_utf16 == expected + 1


def test_low_grace_pitches_survive_text_xml_and_rendering() -> None:
    body = "^q{1,} 2 ^h{5,,} 3 ^q{2,,#3,} 4 ^h{6,7,} 1 |"
    source = f"1=C\n4/4\n{body}"
    score = parse_jianpu_score(source)
    assert body in score_to_jianpu_text(score)
    assert "<svg" in render_jianpu_svg(source)
    for result in (score, musicxml_to_scores(jianpu_to_musicxml(source))[0]):
        events = result.measures[0].events
        assert [
            [(p.degree, p.octave) for p in event.grace_before + event.grace_after]
            for event in events
        ] == [[(1, -1)], [(5, -2)], [(2, -1), (3, -1)], [(6, 0), (7, -1)]]
        assert events[2].grace_before[1].accidental == 1


def test_rekey_grace_keeps_separators_and_low_octaves() -> None:
    source = "1=C\n2/4\n$1 ^q{2,,3} ^h{3,} 4 5$ 0 |"
    result = rekey_text(source.replace("1=C", "1=D"), source)
    assert "^q{1,,2} ^h{2,}" in result.text
    event = parse_jianpu_score(result.text).measures[0].events[1]
    assert [p.octave for p in event.grace_before] == [-1, 0]


def test_low_grace_dots_clear_the_hook_on_both_sides() -> None:
    event = parse_jianpu_score("1=C\n1/4\n^q{1,} ^h{5,,} 2 |").measures[0].events[0]
    for position in ("before", "after"):
        layout = grace_layout(event, PublicationStyle(), position)
        assert layout is not None
        bottom = max(dot.bottom for dot in layout.notes[0].row.octave_boxes)
        assert (
            layout.baseline + bottom
            < layout.connector_points[0][1] - layout.connector_stroke_width
        )


@pytest.mark.parametrize("tuplet", [False, True])
def test_grace_source_links_survive_document_render_and_page_scope(
    tuplet: bool,
) -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
    from score_trans.domain.sources.provenance import apply_text_anchors_to_parts
    from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
    from score_trans.services.render.source_ranges import _tag_score_source_page

    notes = "^q{2,,#3} ^h{2} 2"
    body = f"$1 {notes} 3$" if tuplet else notes
    score = parse_jianpu_score(f"1=C\n2/4\n{body} 0 |")
    event = score.measures[0].events[int(tuplet)]
    event.grace_before[0].source_id = "lead"
    event.grace_before[1].source_id = "second"
    event.grace_before[1].accidental_source_id = "sharp"
    event.grace_after[0].source_id = "after"
    event.pitches[0].source_id = "host"
    doc = scores_to_jianpu_document([score])
    parts = parse_jianpu_parts(doc.text)
    apply_text_anchors_to_parts(parts, doc.anchors)
    restored = parts[0].score
    _tag_score_source_page(restored, 3)
    svg = ET.fromstring(render_score_svg(restored))
    glyphs = [
        (node.get("class"), node.get("data-source-ids"))
        for node in svg.iter()
        if node.get("class") in {"note", "accidental", "octave-dot"}
        and node.get("data-source-ids")
    ]
    assert glyphs == [
        ("note", "p3|host"),
        ("note", "p3|lead"),
        ("octave-dot", "p3|lead"),
        ("accidental", "p3|sharp"),
        ("note", "p3|second"),
        ("note", "p3|after"),
    ]
    assert restored.measures[0].events[int(tuplet)].source_roles["note"] == ["p3|host"]


def test_invalid_grace_anchor_does_not_inherit_host_link() -> None:
    from score_trans.domain.sources.provenance import apply_text_anchors
    from score_trans.models.provenance.schemas import TextAnchor

    text = "1=C\n1/4\n^q{2} 2 |"
    score = parse_jianpu_score(text)
    anchors = [
        TextAnchor(
            source_id=name, role="note", start_utf16=i, end_utf16=i + 1, valid=valid
        )
        for name, i, valid in (
            ("old", text.index("2"), False),
            ("host", text.rindex("2"), True),
        )
    ]
    apply_text_anchors(score, anchors)
    root = ET.fromstring(render_score_svg(score))
    grace = next(node for node in root.iter() if node.get("class") == "grace-notes")
    assert not any(node.get("data-source-ids") for node in grace.iter())
    assert any(node.get("data-source-ids") == "host" for node in root.iter())
