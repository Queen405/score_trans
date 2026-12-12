from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest
from score_trans.domain.jianpu import musicxml_to_jianpu
from score_trans.models.correct.schemas import CorrectionRequest
from score_trans.services.correct.clef_transform import transform_pitch
from score_trans.services.correct.entity_service import (
    DELETABLE_TAGS,
    STRUCTURAL_TAGS,
    CorrectableEntity,
    _rank_candidates,
)
from score_trans.services.correct.musicxml_patch import (
    apply_deletions,
)

from tests.fixtures.correct_helpers import _entity, _pitch


def test_apply_deletions_targets_exact_structural_elements() -> None:
    xml = """<score-partwise><part id="P1">
      <measure number="1"><attributes>
        <clef id="clef-first"><sign>G</sign><line>2</line></clef>
        <time id="time-first"><beats>4</beats><beat-type>4</beat-type></time>
      </attributes><note id="note-before"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note></measure>
      <measure number="2"><attributes>
        <clef id="clef-target"><sign>F</sign><line>4</line></clef>
        <time id="time-target"><beats>3</beats><beat-type>4</beat-type></time>
      </attributes><note id="note-after"><pitch><step>G</step><octave>2</octave></pitch><duration>1</duration></note></measure>
      <measure number="3"><attributes><clef id="clef-stop"><sign>G</sign><line>2</line></clef></attributes>
        <note id="note-stop"><pitch><step>D</step><octave>3</octave></pitch><duration>1</duration></note></measure>
    </part></score-partwise>"""
    entities = {
        "clef": _entity("clef", "clef", "clef-target"),
        "time": _entity("time", "time-whole", "time-target"),
    }

    corrected = ET.fromstring(apply_deletions(xml, ["clef", "time"], entities))

    assert [element.get("id") for element in corrected.iter("clef")] == [
        "clef-first",
        "clef-stop",
    ]
    assert [element.get("id") for element in corrected.iter("time")] == ["time-first"]
    notes = {note.get("id"): note for note in corrected.iter("note")}
    assert _pitch(notes["note-before"]) == ("C", 4)
    assert _pitch(notes["note-after"]) == ("E", 4)
    assert _pitch(notes["note-stop"]) == ("D", 3)


def test_apply_deletions_removes_notation_marks_without_deleting_notes_or_siblings() -> (
    None
):
    xml = """<score-partwise><part><measure>
      <note id="st__dot__slur__ts-s1-i42__art__orn__fermata__bow__finger__arpeggio">
        <pitch><step>C</step><octave>4</octave></pitch><duration>6</duration><type>quarter</type><dot/>
        <tie type="start"/><notations><tied type="start"/><slur type="start"/>
          <articulations><staccato/><accent/></articulations>
          <ornaments><trill-mark/></ornaments><fermata/><arpeggiate/>
          <technical><up-bow/><fingering>1</fingering></technical></notations>
      </note>
      <direction id="st__direction-dynamic"><direction-type><dynamics><f/></dynamics><words>dolce</words></direction-type></direction>
      <direction id="st__direction-wedge"><direction-type><wedge type="crescendo"/></direction-type><sound dynamics="70"/></direction>
    </measure></part></score-partwise>"""
    specs = {
        "dot": ("augmentation-dot", "dot", "AUGMENTATION_DOT"),
        "slur": ("slur", "slur", "SLUR_ABOVE"),
        "tie": ("slur", "t-s1-i42", "SLUR"),
        "art": ("articulation", "art", "STACCATO"),
        "orn": ("ornament", "orn", "TR"),
        "fermata": ("fermata", "fermata", "FERMATA"),
        "bow": ("bow", "bow", "BOW_UP"),
        "finger": ("fingering", "finger", "DIGIT_1"),
        "arpeggio": ("arpeggiato", "arpeggio", "ARPEGGIATO"),
        "direction-dynamic": ("dynamics", "direction-dynamic", "DYNAMICS_F"),
        "direction-wedge": ("wedge", "direction-wedge", "CRESCENDO"),
    }
    entities = {
        key: replace(_entity(key, tag, locator), shape=shape)
        for key, (tag, locator, shape) in specs.items()
    }

    corrected = ET.fromstring(apply_deletions(xml, list(entities), entities))

    note = corrected.find(".//note")
    assert note is not None and note.find("pitch") is not None
    assert note.find("dot") is None
    assert note.find("tie") is None
    assert note.find("notations/tied") is None
    assert note.find("notations/slur") is None
    assert note.find("notations/articulations/staccato") is None
    assert note.find("notations/articulations/accent") is not None
    assert note.find("notations/ornaments/trill-mark") is None
    assert note.find("notations/fermata") is None
    assert note.find("notations/arpeggiate") is None
    assert note.find("notations/technical/up-bow") is None
    assert note.find("notations/technical/fingering") is None
    dynamic_direction = corrected.find(".//direction[@id='st__direction-dynamic']")
    assert dynamic_direction is not None
    assert dynamic_direction.find(".//dynamics") is None
    assert dynamic_direction.find(".//words").text == "dolce"
    wedge_direction = corrected.find(".//direction[@id='st__direction-wedge']")
    assert wedge_direction is not None
    assert wedge_direction.find(".//wedge") is None
    assert wedge_direction.find("sound") is None


def test_deleted_augmentation_dot_is_removed_from_jianpu_and_duration() -> None:
    xml = """<score-partwise><part><measure>
      <attributes><divisions>2</divisions></attributes>
      <note id="st__n-s1-i1__ad-s1-i2"><pitch><step>C</step><octave>4</octave></pitch>
        <duration>3</duration><type>quarter</type><dot/></note>
    </measure></part></score-partwise>"""
    entity = replace(
        _entity("dot", "augmentation-dot", "ad-s1-i2"),
        shape="AUGMENTATION_DOT",
    )

    corrected = apply_deletions(xml, ["dot"], {"dot": entity})

    assert "<dot" not in corrected
    assert "<duration>2</duration>" in corrected
    assert "." not in musicxml_to_jianpu(corrected).splitlines()[-1]


def test_deleted_slur_dynamic_and_articulation_disappear_from_jianpu() -> None:
    xml = """<score-partwise><part><measure>
      <attributes><divisions>1</divisions></attributes>
      <direction id="st__dy-s1-i1"><direction-type><dynamics><f/></dynamics></direction-type></direction>
      <note id="st__n-s1-i2__ss-s1-i4__ar-s1-i5"><pitch><step>C</step><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type><notations><slur type="start"/><articulations><staccato/></articulations></notations></note>
      <note id="st__n-s1-i3__se-s1-i4"><pitch><step>D</step><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type><notations><slur type="stop"/></notations></note>
    </measure></part></score-partwise>"""
    entities = {
        "slur": replace(_entity("slur", "slur", "s-s1-i4"), shape="SLUR_ABOVE"),
        "dynamic": replace(
            _entity("dynamic", "dynamic", "dy-s1-i1"), shape="DYNAMICS_F"
        ),
        "articulation": replace(
            _entity("articulation", "articulation", "ar-s1-i5"),
            shape="STACCATO",
        ),
    }

    corrected = apply_deletions(xml, list(entities), entities)
    text = musicxml_to_jianpu(corrected).splitlines()[-1]

    assert "\\f" not in text
    assert "^." not in text
    assert "(" not in text and ")" not in text


@pytest.mark.parametrize("dynamic", ["p", "pp", "mp", "mf", "f", "ff", "sfz"])
def test_delete_unidentified_musicxml_dynamic_linked_through_note_id(
    dynamic: str,
) -> None:
    # Audiveris exports dynamics without a direction id and stores their source
    # id in the associated note's provenance id instead.
    xml = f"""<score-partwise><part><measure>
      <attributes><divisions>1</divisions></attributes>
      <direction><direction-type><dynamics><{dynamic}/></dynamics></direction-type></direction>
      <note id="st__n-s1-i1__dy-s1-i9"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""
    entity = replace(
        _entity("dynamic", "dynamic", "dy-s1-i9"),
        shape=f"DYNAMICS_{dynamic.upper()}",
    )

    corrected = apply_deletions(xml, ["dynamic"], {"dynamic": entity})
    text = musicxml_to_jianpu(corrected)

    assert f"\\{dynamic}" not in text
    assert "<dynamics" not in corrected


def test_deleted_tuplet_removes_timing_modification_from_jianpu() -> None:
    xml = """<score-partwise><part><measure>
      <attributes><divisions>3</divisions></attributes>
      <note id="st__n-s1-i1__tu-s1-i9"><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><type>eighth</type>
        <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
        <notations><tuplet type="start"/></notations></note>
      <note id="st__n-s1-i2__tu-s1-i9"><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><type>eighth</type>
        <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
        <notations><tuplet type="stop"/></notations></note>
    </measure></part></score-partwise>"""
    entity = replace(_entity("tuplet", "tuplet", "tu-s1-i9"), shape="TUPLET_THREE")

    corrected = apply_deletions(xml, ["tuplet"], {"tuplet": entity})

    assert "<time-modification>" not in corrected
    assert "<tuplet" not in corrected


def test_correction_request_accepts_empty_deleted_source_ids() -> None:
    """B 方案：允许提交空删除列表（语义=不删除任何标记，用于恢复全部）。"""
    request = CorrectionRequest(
        original_musicxml="<score-partwise/>",
        omr_file_id="omr",
        source_map_file_id="map",
        deleted_source_ids=[],
    )
    assert request.deleted_source_ids == []


def test_structural_marks_are_editable_without_exposing_whole_chords() -> None:
    assert STRUCTURAL_TAGS <= DELETABLE_TAGS
    assert {"head", "slur", "tie"} <= DELETABLE_TAGS
    assert "chord" not in DELETABLE_TAGS


def test_candidate_ranking_normalizes_audiveris_inter_grades() -> None:
    ranked = _rank_candidates(
        (
            ("CLASSIFIER", 0.98, "audiveris_shape_classifier"),
            ("MANUAL", 3.0, "audiveris_inter_grade"),
            ("ALGORITHMIC", 2.0, "audiveris_inter_grade"),
            ("LOW", 0.42, "audiveris_notehead_template"),
        )
    )

    assert ranked == (
        ("MANUAL", 1.0, "audiveris_inter_grade"),
        ("ALGORITHMIC", 0.99, "audiveris_inter_grade"),
        ("CLASSIFIER", 0.98, "audiveris_shape_classifier"),
        ("LOW", 0.42, "audiveris_notehead_template"),
    )


def test_apply_deletions_empty_list_preserves_every_element() -> None:
    """空删除列表不得改动任何音符或结构元素（语义等价，非字符串相等）。"""
    xml = """<score-partwise><part id="P1">
      <measure number="1"><attributes>
        <clef id="clef-first"><sign>G</sign><line>2</line></clef>
        <time id="time-first"><beats>4</beats><beat-type>4</beat-type></time>
      </attributes><note id="note-before"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note></measure>
    </part></score-partwise>"""
    entities: dict[str, CorrectableEntity] = {}

    original = ET.fromstring(xml)
    corrected = ET.fromstring(apply_deletions(xml, [], entities))

    assert len(list(corrected.iter("note"))) == len(list(original.iter("note")))
    assert len(list(corrected.iter("clef"))) == len(list(original.iter("clef")))
    assert len(list(corrected.iter("time"))) == len(list(original.iter("time")))
    notes = {note.get("id"): note for note in corrected.iter("note")}
    assert _pitch(notes["note-before"]) == ("C", 4)


def test_deleted_note_head_is_visible_rest_in_jianpu() -> None:
    """删除有音高音符后：MusicXML 与简谱均用休止符占拍保节奏。"""
    xml = """<score-partwise><part id="P1"><measure number="1">
      <note id="note-target"><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type></note>
      <note id="note-other"><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type></note>
    </measure></part></score-partwise>"""
    entity = _entity("head", "head", "note-target")

    working = apply_deletions(xml, ["head"], {"head": entity})
    text = musicxml_to_jianpu(working)

    assert "h0 h5 |" in text


def test_clef_transform_accounts_for_octave_change() -> None:
    assert transform_pitch("C", 0.0, 4, "G", 2, "G", 2, -1, 0) == ("C", 0.0, 5)


def test_delete_note_head_preserves_rhythm_as_rest() -> None:
    xml = """<score-partwise><part id="P1"><measure number="1">
      <note id="note-target"><pitch><step>C</step><alter>-1</alter><octave>4</octave></pitch>
        <duration>2</duration><voice>1</voice><type>half</type><accidental>flat</accidental></note>
    </measure></part></score-partwise>"""
    entity = _entity("head", "head", "note-target")

    corrected = ET.fromstring(apply_deletions(xml, ["head"], {"head": entity}))

    note = corrected.find("./part/measure/note")
    assert note is not None
    assert note.find("rest") is not None
    assert note.find("pitch") is None
    assert note.findtext("duration") == "2"
    assert note.findtext("type") == "half"
    # 删除产生的休止符必须可序列化，保持简谱与 MusicXML 时间轴一致。
    assert note.get("print-object") != "no"


def test_apply_deletions_rejects_unknown_or_ambiguous_locator() -> None:
    xml = '<score-partwise><part id="P1"><measure><attributes><key id="same"/></attributes></measure><measure><attributes><key id="same"/></attributes></measure></part></score-partwise>'
    with pytest.raises(ValueError, match="无法定位"):
        apply_deletions(xml, ["missing"], {})
    entity = _entity("key", "key", "same")
    with pytest.raises(ValueError, match="不唯一"):
        apply_deletions(xml, ["key"], {"key": entity})


def test_apply_deletions_skips_phantom_reference_instead_of_aborting() -> None:
    """Audiveris 的 score-link-map 偶尔引用 MusicXML 未导出的 id（结构元素尤甚）。
    定位到 0 个元素时跳过该标记（无可删除对象），其余删除照常应用，不中断整批。"""
    xml = """<score-partwise><part id="P1"><measure number="1">
      <attributes><key id="key-real"><fifths>-2</fifths></key></attributes>
      <note id="note-real"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
    </measure></part></score-partwise>"""
    phantom = _entity("phantom", "key", "key-s1-i4997")
    real_head = _entity("head", "head", "note-real")

    corrected = ET.fromstring(
        apply_deletions(
            xml, ["phantom", "head"], {"phantom": phantom, "head": real_head}
        )
    )

    # 幻影调号被跳过：原 key 仍在
    assert len(list(corrected.iter("key"))) == 1
    # 真实音符被删除并改为休止符
    note = corrected.find(".//note")
    assert note is not None
    assert note.find("rest") is not None
    assert note.find("pitch") is None
    assert note.get("print-object") != "no"
