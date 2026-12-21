from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest
from score_trans.domain.jianpu import musicxml_to_jianpu
from score_trans.services.correct.entity_service import (
    CorrectableGlyph,
)
from score_trans.services.correct.musicxml_patch import (
    apply_candidate_selections,
    apply_deletions,
)

from tests.fixtures.correct_helpers import _candidate_entity, _entity, _pitch


def test_pedal_candidate_is_inserted_when_audiveris_omits_musicxml_direction() -> None:
    pedal = replace(
        _entity("pedal", "pedal", "direction-pedal"),
        shape="PEDAL_MARK",
        bounds=(40, 10, 12, 8),
        staff="1",
        candidates=(
            ("PEDAL_MARK", 0.8, "audiveris_shape_classifier"),
            ("PEDAL_UP_MARK", 0.2, "audiveris_shape_classifier"),
        ),
    )
    note = replace(
        _entity("note", "head", "note-1"),
        bounds=(50, 20, 10, 10),
        staff="1",
    )
    xml = '<score-partwise><part><measure><note id="note-1"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note></measure></part></score-partwise>'

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"pedal": "PEDAL_UP_MARK"},
            {"pedal": pedal, "note": note},
        )
    )

    direction = corrected.find(".//direction")
    assert direction is not None
    assert direction.find("direction-type/pedal").get("type") == "stop"
    assert direction.find("sound").get("damper-pedal") == "no"
    assert list(corrected.find(".//measure"))[0] is direction


def test_unrecognized_notehead_candidate_inserts_note_at_glyph_position() -> None:
    neighbor = replace(
        _entity("s1:i10", "head", "note-neighbor", inter_id="10"),
        shape="NOTEHEAD_BLACK",
        bounds=(10, 10, 12, 8),
        staff="2",
        pitch=0,
    )
    glyph = CorrectableGlyph(
        glyph_id="s1:g99",
        bounds=(30, 3, 12, 8),
        hit_path="M30 3h12v8z",
        candidates=(
            ("NOTEHEAD_BLACK", 0.73, "audiveris_notehead_template"),
            ("NOTEHEAD_VOID", 0.61, "audiveris_notehead_template"),
        ),
        tag="unrecognized-head",
        shape="UNKNOWN",
        grade=0,
        staff="2",
        pitch=-1,
        part_id="P1",
        measure_number="1",
    )
    xml = (
        '<score-partwise><part id="P1"><measure number="1">'
        "<attributes><divisions>1</divisions></attributes>"
        '<note id="note-neighbor"><pitch><step>C</step><octave>4</octave></pitch>'
        "<duration>1</duration><voice>3</voice><type>quarter</type><staff>2</staff></note>"
        "</measure></part></score-partwise>"
    )

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {glyph.glyph_id: "NOTEHEAD_VOID"},
            {neighbor.source_id: neighbor},
            {glyph.glyph_id: glyph},
        )
    )

    notes = corrected.findall(".//measure/note")
    assert len(notes) == 2
    inserted = notes[1]
    assert inserted.get("id") == "st__n-s1-g99"
    assert inserted.findtext("pitch/step") == "D"
    assert inserted.findtext("pitch/octave") == "4"
    assert inserted.findtext("duration") == "2"
    assert inserted.findtext("type") == "half"
    assert inserted.findtext("voice") == "3"
    assert inserted.findtext("staff") == "2"


def test_deleting_unrecognized_glyph_is_valid_and_does_not_insert_it() -> None:
    glyph = CorrectableGlyph(
        glyph_id="s1:g99",
        bounds=(30, 3, 12, 8),
        hit_path="M30 3h12v8z",
        candidates=(("NOTEHEAD_BLACK", 0.73, "audiveris_notehead_template"),),
        tag="unrecognized-head",
        shape="UNKNOWN",
        grade=0,
    )
    xml = '<score-partwise><part><measure number="1" /></part></score-partwise>'

    assert ET.tostring(
        ET.fromstring(
            apply_deletions(xml, [glyph.glyph_id], {}, {glyph.glyph_id: glyph})
        )
    ) == ET.tostring(ET.fromstring(xml))
    with pytest.raises(ValueError, match="无法定位待删除标记"):
        apply_deletions(xml, ["s1:g404"], {}, {glyph.glyph_id: glyph})


def test_unexported_musicxml_head_inter_is_inserted_when_candidate_is_selected() -> (
    None
):
    neighbor = replace(
        _entity("s1:i10", "head", "note-neighbor", inter_id="10"),
        shape="NOTEHEAD_BLACK",
        bounds=(10, 10, 12, 8),
        staff="1",
        pitch=0,
    )
    omitted = replace(
        _entity("s1:i99", "head", "note-omitted", inter_id="99"),
        shape="NOTEHEAD_BLACK",
        bounds=(30, 3, 12, 8),
        staff="1",
        pitch=-1,
        part_id="P1",
        measure_number="1",
        candidates=(
            ("NOTEHEAD_BLACK", 0.38, "audiveris_shape_classifier"),
            ("NOTEHEAD_VOID", 0.31, "audiveris_shape_classifier"),
        ),
    )
    xml = (
        '<score-partwise><part id="P1"><measure number="1">'
        "<attributes><divisions>1</divisions></attributes>"
        '<note id="note-neighbor"><pitch><step>C</step><octave>4</octave></pitch>'
        "<duration>1</duration><type>quarter</type></note>"
        "</measure></part></score-partwise>"
    )

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {omitted.source_id: "NOTEHEAD_VOID"},
            {neighbor.source_id: neighbor, omitted.source_id: omitted},
        )
    )

    notes = corrected.findall(".//measure/note")
    assert len(notes) == 2
    inserted = notes[1]
    assert inserted.get("id") == "st__n-s1-i99"
    assert inserted.findtext("type") == "half"
    assert inserted.findtext("pitch/step") == "D"


def test_missing_clef_current_candidate_is_inserted_without_pitch_transform() -> None:
    clef = replace(
        _candidate_entity("clef-missing", "clef", "clef-missing", "G_CLEF", "F_CLEF"),
        bounds=(10, 5, 12, 30),
        staff="1",
    )
    anchor = replace(
        _entity("head-one", "head", "note-one"),
        bounds=(100, 15, 12, 12),
        staff="1",
        pitch=2.0,
    )
    xml = """<score-partwise><part><measure>
      <note id="note-one"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"clef-missing": "G_CLEF"},
            {"clef-missing": clef, "head-one": anchor},
        )
    )

    assert corrected.findtext(".//clef/sign") == "G"
    assert _pitch(next(corrected.iter("note"))) == ("C", 4)


def test_missing_pedal_current_candidate_is_inserted() -> None:
    pedal = replace(
        _candidate_entity(
            "pedal", "pedal", "direction-pedal", "PEDAL_MARK", "PEDAL_UP_MARK"
        ),
        bounds=(40, 10, 12, 8),
        staff="1",
    )
    note = replace(
        _entity("note", "head", "note-1"),
        bounds=(50, 20, 10, 10),
        staff="1",
    )
    xml = '<score-partwise><part><measure><note id="note-1"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note></measure></part></score-partwise>'

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"pedal": "PEDAL_MARK"},
            {"pedal": pedal, "note": note},
        )
    )

    assert corrected.find(".//direction-type/pedal").get("type") == "start"
    assert corrected.find(".//sound").get("damper-pedal") == "yes"


def test_tuplet_candidate_updates_whole_group_and_jianpu() -> None:
    tuplet = _candidate_entity(
        "tuplet", "tuplet", "tuplet-source", "TUPLET_THREE", "TUPLET_SIX"
    )
    notes = []
    for index, step in enumerate("CDEFGA"):
        note_id = f"note-{index}"
        notations = ""
        if index == 0:
            note_id = "st__group__tuplet-source__first"
            notations = '<notations><tuplet type="start"><tuplet-actual><tuplet-number>3</tuplet-number></tuplet-actual></tuplet></notations>'
        elif index == 5:
            note_id = "st__group__tuplet-source__last"
            notations = '<notations><tuplet type="stop"><tuplet-actual><tuplet-number>3</tuplet-number></tuplet-actual></tuplet></notations>'
        notes.append(
            f'<note id="{note_id}"><pitch><step>{step}</step><octave>4</octave></pitch>'
            "<duration>1</duration><type>eighth</type>"
            "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"
            f"{notations}</note>"
        )
    xml = (
        '<score-partwise><part id="P1"><measure number="1"><attributes><divisions>2</divisions></attributes>'
        + "".join(notes)
        + "</measure></part></score-partwise>"
    )

    corrected_xml = apply_candidate_selections(
        xml, {"tuplet": "TUPLET_SIX"}, {"tuplet": tuplet}
    )
    corrected = ET.fromstring(corrected_xml)

    assert [
        item.text
        for item in corrected.findall(".//note/time-modification/actual-notes")
    ] == ["6"] * 6
    assert [
        item.text
        for item in corrected.findall(".//note/time-modification/normal-notes")
    ] == ["4"] * 6
    assert [
        item.findtext("tuplet-actual/tuplet-number")
        for item in corrected.iter("tuplet")
    ] == ["6", "6"]
    assert musicxml_to_jianpu(corrected_xml) != musicxml_to_jianpu(xml)


def test_replacing_marks_preserves_sibling_notations_and_direction_content() -> None:
    articulation = _candidate_entity(
        "articulation", "articulation", "note-target", "STACCATO", "TENUTO"
    )
    ornament = _candidate_entity("ornament", "ornament", "note-target", "TR", "MORDENT")
    dynamic = _candidate_entity(
        "dynamic", "dynamic", "direction-dynamic", "DYNAMICS_F", "DYNAMICS_P"
    )
    xml = """<score-partwise><part><measure>
      <direction id="direction-dynamic"><direction-type><dynamics><f/></dynamics></direction-type><direction-type><words>dolce</words></direction-type><sound/></direction>
      <note id="note-target"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type>
        <notations><articulations><accent/><staccato/></articulations><ornaments><trill-mark/><turn/></ornaments></notations>
      </note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {
                "articulation": "TENUTO",
                "ornament": "MORDENT",
                "dynamic": "DYNAMICS_P",
            },
            {
                "articulation": articulation,
                "ornament": ornament,
                "dynamic": dynamic,
            },
        )
    )

    articulations = [item.tag for item in corrected.findall(".//articulations/*")]
    ornaments = [item.tag for item in corrected.findall(".//ornaments/*")]
    assert articulations == ["accent", "tenuto"]
    assert ornaments == ["turn", "mordent"]
    assert corrected.findtext(".//direction/words") is None
    assert corrected.findtext(".//direction-type/words") == "dolce"
    assert corrected.find(".//dynamics/p") is not None
    direction = corrected.find(".//direction")
    assert direction is not None
    assert [item.tag for item in direction][-1] == "sound"


def test_new_note_children_follow_musicxml_schema_order() -> None:
    head = _candidate_entity(
        "head", "head", "note-target", "NOTEHEAD_BLACK", "NOTEHEAD_CROSS"
    )
    alter = _candidate_entity("alter", "alter", "note-target", "SHARP", "FLAT")
    xml = """<score-partwise><part><measure>
      <note id="note-target"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type><time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification><notations/></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"head": "NOTEHEAD_CROSS", "alter": "FLAT"},
            {"head": head, "alter": alter},
        )
    )

    names = [item.tag for item in corrected.find(".//note")]
    assert names == [
        "pitch",
        "duration",
        "type",
        "accidental",
        "time-modification",
        "notehead",
        "notations",
    ]


def test_duration_candidate_uses_notated_type_not_incorrect_raw_duration() -> None:
    head = _candidate_entity(
        "head", "head", "note-target", "WHOLE_NOTE", "NOTEHEAD_BLACK"
    )
    xml = '<score-partwise><part><measure><note id="note-target"><pitch><step>C</step><octave>4</octave></pitch><duration>10</duration><type>whole</type></note></measure></part></score-partwise>'

    corrected = ET.fromstring(
        apply_candidate_selections(xml, {"head": "NOTEHEAD_BLACK"}, {"head": head})
    )

    assert corrected.findtext(".//note/duration") == "1"
    assert corrected.findtext(".//note/type") == "quarter"


@pytest.mark.parametrize("shape", ["STACCATISSIMO", "STACCATISSIMO_BELOW"])
def test_staccatissimo_replaces_and_deletes_only_the_selected_mark(shape: str) -> None:
    xml = """<score-partwise><part id="P1"><measure number="1">
    <note id="n-target"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration>
    <notations><articulations><accent/><staccato/></articulations></notations></note>
    </measure></part></score-partwise>"""
    entity = _candidate_entity("mark", "articulation", "n-target", "STACCATO", shape)
    corrected = apply_candidate_selections(xml, {"mark": shape}, {"mark": entity})
    selected = ET.fromstring(corrected).findall(".//articulations/*")
    assert [n.tag for n in selected] == ["accent", "staccatissimo"]
    deleted = apply_deletions(
        corrected, ["mark"], {"mark": replace(entity, shape=shape)}
    )
    assert [n.tag for n in ET.fromstring(deleted).findall(".//articulations/*")] == [
        "accent"
    ]
