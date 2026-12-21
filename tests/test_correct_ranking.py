from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest
from score_trans.models.correct.schemas import CorrectionRequest
from score_trans.services.correct.entity_service import (
    CorrectableGlyph,
    _candidates_for_family,
    _rank_candidates,
)
from score_trans.services.correct.musicxml_patch import (
    apply_candidate_selections,
)
from score_trans.services.overlay.omr_parser import _parse_inter

from tests.fixtures.correct_helpers import _candidate_entity, _entity


def test_rank_candidates_keeps_recognized_shape_when_outscored() -> None:
    """Top-5 截断时也必须保留当前识别形状，否则改选后无法恢复原始结果。"""
    ranked = _rank_candidates(
        tuple(
            (f"SHAPE_{index}", 0.9 - index * 0.05, "audiveris_shape_classifier")
            for index in range(6)
        )
        + (("CURRENT", 0.01, "audiveris_inter_grade"),),
        "CURRENT",
    )

    assert len(ranked) == 5
    assert ranked[-1][0] == "CURRENT"
    assert "SHAPE_5" not in {item[0] for item in ranked}


@pytest.mark.parametrize(
    ("tag", "valid_shape", "invalid_shape"),
    [
        ("time-whole", "TIME_FOUR_FOUR", "NOTEHEAD_BLACK"),
        ("rest", "QUARTER_REST", "NOTEHEAD_VOID"),
        ("alter", "SHARP", "NOTEHEAD_BLACK"),
        ("articulation", "STACCATISSIMO", "STACCATO_REST"),
        ("articulation", "STACCATISSIMO_BELOW", "MORDENT"),
        ("dynamics", "DYNAMICS_F", "NOTEHEAD_BLACK"),
    ],
)
def test_candidate_family_filter_rejects_cross_family_shapes(
    tag: str, valid_shape: str, invalid_shape: str
) -> None:
    candidates = (
        (valid_shape, 0.7, "audiveris_shape_classifier"),
        (invalid_shape, 0.99, "audiveris_shape_classifier"),
    )

    assert _candidates_for_family(candidates, tag) == (candidates[0],)


@pytest.mark.parametrize(
    ("beats", "shape"), [("4", "TIME_FOUR_EIGHT"), ("9", "TIME_NINE_EIGHT")]
)
def test_stacked_time_candidate_updates_signature(beats: str, shape: str) -> None:
    """叠放拍号应保留原始分子与分母，纠错回写时也不能约分。"""
    inter = _parse_inter(
        ET.fromstring(
            f'<time-pair time-rational="{beats}/8"><bounds w="12" h="24"/></time-pair>'
        )
    )
    assert inter is not None and inter.shape == shape
    entity = replace(
        _entity("s1:i9", "time-whole", "t-s1-i9"),
        shape="TIME_THREE_FOUR",
        candidates=(
            ("TIME_THREE_FOUR", 0.9, "audiveris_inter_grade"),
            (shape, 0.7, "audiveris_shape_classifier_composite"),
        ),
    )
    xml = """<score-partwise><part><measure number="1">
      <attributes><time id="t-s1-i9"><beats>3</beats><beat-type>4</beat-type></time></attributes>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(xml, {"s1:i9": shape}, {"s1:i9": entity})
    )

    assert corrected.findtext(".//time/beats") == beats
    assert corrected.findtext(".//time/beat-type") == "8"


def test_offset_glyph_is_inserted_before_chord_head_without_joining_it() -> None:
    """离和弦列很远的 glyph 仍是独立音符（近似的降级行为，不是和弦）。"""
    head_entity = replace(
        _entity("n-s1-i1", "head", "n-s1-i1"),
        bounds=(100, 20, 10, 10),
        shape="NOTEHEAD_BLACK",
        staff="1",
        pitch=0.0,
    )
    follower_entity = replace(
        _entity("n-s1-i2", "head", "n-s1-i2", inter_id="2"),
        bounds=(50, 20, 10, 10),
        shape="NOTEHEAD_BLACK",
        staff="1",
        pitch=2.0,
    )
    glyph = CorrectableGlyph(
        glyph_id="s1:g7",
        bounds=(5, 20, 8, 10),
        hit_path="M5 20h8v10z",
        candidates=(("NOTEHEAD_BLACK", 0.8, "audiveris_notehead_template"),),
        tag="head",
        shape="NOTEHEAD_BLACK",
        grade=0.0,
        staff="1",
        pitch=0.0,
        part_id="P1",
        measure_number="1",
    )
    xml = """<score-partwise><part id="P1"><measure number="1">
      <attributes><divisions>4</divisions></attributes>
      <note id="n-s1-i1"><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note id="n-s1-i2"><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"s1:g7": "NOTEHEAD_BLACK"},
            {"n-s1-i1": head_entity, "n-s1-i2": follower_entity},
            {"s1:g7": glyph},
        )
    )

    notes = corrected.findall(".//measure/note")
    inserted = [note for note in notes if note.get("id", "").startswith("st__n-s1-g7")]
    assert len(inserted) == 1
    assert notes.index(inserted[0]) == 0
    assert inserted[0].find("chord") is None
    assert notes.index(inserted[0]) + 1 == next(
        index for index, note in enumerate(notes) if note.get("id") == "n-s1-i1"
    )
    assert notes[-1].find("chord") is not None


def test_phantom_candidate_is_not_reported_as_applied() -> None:
    """定位不到 MusicXML 元素的候选不能返回为已应用。"""
    entity = _candidate_entity("k-s1-i7", "key", "k-s1-i7", "KEY_SHARP_2", "KEY_FLAT_2")
    xml = """<score-partwise><part><measure number="1">
      <attributes><key><fifths>0</fifths></key></attributes>
    </measure></part></score-partwise>"""
    applied: dict[str, str] = {}

    corrected = apply_candidate_selections(
        xml, {"k-s1-i7": "KEY_FLAT_2"}, {"k-s1-i7": entity}, applied_out=applied
    )

    assert applied == {}
    assert ET.fromstring(corrected).findtext(".//key/fifths") == "0"


def test_applied_candidate_is_reported_for_real_target() -> None:
    """能定位到目标的候选应出现在 applied 集合中。"""
    entity = replace(
        _entity("s1:i9", "time-whole", "t-s1-i9"),
        shape="TIME_THREE_FOUR",
        candidates=(
            ("TIME_THREE_FOUR", 0.9, "audiveris_inter_grade"),
            ("TIME_NINE_EIGHT", 0.7, "audiveris_shape_classifier_composite"),
        ),
    )
    xml = """<score-partwise><part><measure number="1">
      <attributes><time id="t-s1-i9"><beats>3</beats><beat-type>4</beat-type></time></attributes>
    </measure></part></score-partwise>"""
    applied: dict[str, str] = {}

    apply_candidate_selections(
        xml, {"s1:i9": "TIME_NINE_EIGHT"}, {"s1:i9": entity}, applied_out=applied
    )

    assert applied == {"s1:i9": "TIME_NINE_EIGHT"}


def test_apply_rejects_overlapping_delete_and_candidate() -> None:
    """同一标记不能既删除又选候选，避免先删后改产生的歧义。"""
    from score_trans.exec.correct.actions import CorrectActions

    request = CorrectionRequest(
        original_musicxml="<score-partwise/>",
        omr_file_id="omr",
        source_map_file_id="map",
        deleted_source_ids=["s1:i1"],
        candidate_selections={"s1:i1": "NOTEHEAD_VOID"},
    )

    with pytest.raises(ValueError, match="同时删除并选择候选"):
        CorrectActions().apply_corrections(request)
