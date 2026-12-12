from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import pytest
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.models.correct.schemas import ConversionOptionsDTO, CorrectionRequest
from score_trans.models.provenance.schemas import (
    BoundingBox,
    MusicXmlLocator,
    SourceElement,
    SourceMap,
    SourceMapSheet,
    SourceTextAttachment,
    TextPlacementAnchor,
)
from score_trans.models.score import JianpuScore
from score_trans.services.correct.correction_service import (
    CorrectionService,
    _document_title,
)
from score_trans.services.correct.entity_service import (
    extract_entities,
)
from score_trans.services.correct.musicxml_patch import (
    apply_candidate_selections,
    apply_deletions,
)

from tests.fixtures.correct_helpers import _candidate_entity, _entity


def test_candidate_selection_rejects_unknown_candidate_atomically() -> None:
    entity = _entity("head", "head", "note-1")
    with pytest.raises(ValueError, match="不包含候选"):
        apply_candidate_selections(
            '<score-partwise><part><measure><note id="note-1"/></measure></part></score-partwise>',
            {"head": "NOT_A_CANDIDATE"},
            {"head": entity},
        )


def test_musicxml_locator_does_not_confuse_numeric_id_prefixes() -> None:
    first = _candidate_entity(
        "s1:i1", "head", "n-s1-i1", "NOTEHEAD_BLACK", "NOTEHEAD_CROSS"
    )
    tenth = _candidate_entity(
        "s1:i10", "head", "n-s1-i10", "NOTEHEAD_BLACK", "NOTEHEAD_VOID"
    )
    xml = """<score-partwise><part><measure>
      <note id="st__n-s1-i1"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
      <note id="st__n-s1-i10"><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"s1:i1": "NOTEHEAD_CROSS", "s1:i10": "NOTEHEAD_VOID"},
            {"s1:i1": first, "s1:i10": tenth},
        )
    )

    notes = {note.get("id"): note for note in corrected.iter("note")}
    assert notes["st__n-s1-i1"].findtext("notehead") == "x"
    assert notes["st__n-s1-i1"].findtext("type") == "quarter"
    assert notes["st__n-s1-i10"].findtext("type") == "half"
    assert notes["st__n-s1-i10"].findtext("duration") == "2"


def test_unexported_head_does_not_reuse_longer_numeric_id_match() -> None:
    omitted = replace(
        _candidate_entity(
            "s1:i1", "head", "n-s1-i1", "NOTEHEAD_BLACK", "NOTEHEAD_VOID"
        ),
        inter_id="1",
        bounds=(30, 3, 12, 8),
        staff="1",
        pitch=-1,
        part_id="P1",
        measure_number="1",
    )
    neighbor = replace(
        _entity("s1:i10", "head", "n-s1-i10", inter_id="10"),
        shape="NOTEHEAD_BLACK",
        bounds=(10, 10, 12, 8),
        staff="1",
        pitch=0,
    )
    xml = """<score-partwise><part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
      <note id="st__n-s1-i10"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(
            xml,
            {"s1:i1": "NOTEHEAD_VOID"},
            {"s1:i1": omitted, "s1:i10": neighbor},
        )
    )

    notes = list(corrected.iter("note"))
    assert len(notes) == 2
    assert notes[0].get("id") == "st__n-s1-i10"
    assert notes[0].findtext("type") == "quarter"
    assert notes[1].get("id") == "st__n-s1-i1"
    assert notes[1].findtext("type") == "half"
    assert notes[1].findtext("pitch/step") == "D"


def test_wedge_locator_prefix_collision_does_not_change_other_wedges() -> None:
    wedge = _candidate_entity("s1:i1", "wedge", "wg-s1-i1", "CRESCENDO", "DIMINUENDO")
    xml = """<score-partwise><part><measure>
      <direction id="wg-s1-i1-start"><direction-type><wedge type="crescendo"/></direction-type></direction>
      <direction id="wg-s1-i1-stop"><direction-type><wedge type="stop"/></direction-type></direction>
      <direction id="wg-s1-i10-start"><direction-type><wedge type="crescendo"/></direction-type></direction>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(xml, {"s1:i1": "DIMINUENDO"}, {"s1:i1": wedge})
    )

    directions = {item.get("id"): item for item in corrected.iter("direction")}
    assert directions["wg-s1-i1-start"].find(".//wedge").get("type") == "diminuendo"
    assert directions["wg-s1-i1-stop"].find(".//wedge").get("type") == "stop"
    assert directions["wg-s1-i10-start"].find(".//wedge").get("type") == "crescendo"


def test_slur_locator_matches_musicxml_start_and_end_roles() -> None:
    slur = _candidate_entity("s1:i42", "slur", "s-s1-i42", "SLUR_ABOVE", "SLUR_BELOW")
    xml = """<score-partwise><part><measure>
      <note id="st__ss-s1-i42"><notations><slur type="start" placement="above"/></notations></note>
      <note id="st__se-s1-i42"><notations><slur type="stop" placement="above"/></notations></note>
    </measure></part></score-partwise>"""

    corrected = ET.fromstring(
        apply_candidate_selections(xml, {"s1:i42": "SLUR_BELOW"}, {"s1:i42": slur})
    )

    assert [item.get("placement") for item in corrected.iter("slur")] == [
        "below",
        "below",
    ]


def test_extract_entities_uses_sheet_scoped_source_map_and_omr_dimensions(
    tmp_path: Path,
) -> None:
    omr = tmp_path / "score.omr"
    sheet_xml = """<sheet><picture width="1000" height="1400"/><inters>
      <clef id="10" shape="F_CLEF"><bounds x="10" y="20" w="30" h="40"/></clef>
      <stem id="11" shape="STEM"><bounds x="50" y="60" w="4" h="80"/></stem>
    </inters></sheet>"""
    with ZipFile(omr, "w") as archive:
        archive.writestr("book/sheet#1/sheet#1.xml", sheet_xml)
    source_map = SourceMap(
        sheets=[
            SourceMapSheet(
                sheet_index=1,
                width=1000,
                height=1400,
                overlay_file="overlay.png",
                elements=[
                    SourceElement(
                        source_id="clef0-s1-i10",
                        inter_id=10,
                        shape="F_CLEF",
                        grade=0.9,
                        bounds=BoundingBox(x=10, y=20, width=30, height=40),
                        hit_path="M10 20h30v40z",
                        musicxml_locator=MusicXmlLocator(contains="clef-target"),
                    ),
                    SourceElement(
                        source_id="stem0-s1-i11",
                        inter_id=11,
                        shape="STEM",
                        grade=0.9,
                        bounds=BoundingBox(x=50, y=60, width=4, height=80),
                        hit_path="M50 60h4v80z",
                        musicxml_locator=MusicXmlLocator(contains="note-target"),
                    ),
                ],
            )
        ]
    )

    sheets = extract_entities(omr, source_map)

    assert len(sheets) == 1
    assert (sheets[0].width, sheets[0].height) == (1000, 1400)
    assert [entity.source_id for entity in sheets[0].entities] == ["clef0-s1-i10"]


def test_correction_request_preserves_text_attachments_and_title() -> None:
    title = SourceTextAttachment(
        id="title-1",
        text="月亮之上",
        role="title",
        anchor=TextPlacementAnchor(kind="score_start"),
    )
    request = CorrectionRequest(
        original_musicxml="<score-partwise/>",
        omr_file_id="omr",
        source_map_file_id="map",
        deleted_source_ids=["source-1"],
        text_attachments=[title],
    )

    assert request.text_attachments == [title]
    assert (
        _document_title(
            ConversionOptionsDTO(),
            request.text_attachments,
            [JianpuScore(title="旧标题")],
        )
        == "月亮之上"
    )


def test_correction_forwards_a4_layout_controls(tmp_path: Path) -> None:
    class CapturingRenderer:
        def __init__(self) -> None:
            self.kwargs: dict[str, object] = {}

        def render_scores_a4_svg_page_results(self, _scores, output_path, **kwargs):
            self.kwargs = dict(kwargs)
            output_path.write_text("<svg/>", encoding="utf-8")
            return [type("RenderedPage", (), {"path": output_path})()]

    renderer = CapturingRenderer()
    service = CorrectionService(render_service=renderer)
    options = ConversionOptionsDTO(
        jianpu_content_scale_percent=75,
        jianpu_system_gap_percent=88,
        jianpu_short_note_gap_percent=85,
        jianpu_beat_gap_percent=140,
        jianpu_break_beams_at_beat=True,
        jianpu_measures_per_system=4,
        jianpu_margin_top_mm=15.5,
        jianpu_header_gap_mm=7.5,
        jianpu_footer_protection_mm=4,
        jianpu_note_font="noto-serif",
        jianpu_note_weight=520,
        jianpu_note_size_percent=120,
        jianpu_lyric_size_percent=85,
        jianpu_title_size_percent=130,
        jianpu_annotation_size_percent=95,
        jianpu_part_gap_percent=120,
        jianpu_voice_gap_percent=130,
        jianpu_lyric_line_gap_percent=140,
        jianpu_lyric_note_gap_percent=150,
    )

    service.correct(
        jianpu_to_musicxml("1=C\n4/4\n1 2 |"),
        [],
        {},
        options,
        tmp_path,
    )

    assert renderer.kwargs["content_scale_percent"] == 75
    assert renderer.kwargs["system_gap_percent"] == 88
    assert renderer.kwargs["short_note_gap_percent"] == 85
    assert renderer.kwargs["beat_gap_percent"] == 140
    assert renderer.kwargs["break_beams_at_beat"] is True
    assert renderer.kwargs["measures_per_system"] == 4
    layout = renderer.kwargs["layout"]
    assert layout.margin_top_mm == 15.5
    assert layout.header_gap_mm == 7.5
    assert layout.footer_protection_mm == 4
    assert layout.note_font == "noto-serif"
    assert layout.note_weight == 520
    assert layout.note_size_percent == 120
    assert layout.lyric_size_percent == 85
    assert layout.title_size_percent == 130
    assert layout.annotation_size_percent == 95
    assert layout.part_gap_percent == 120
    assert layout.voice_gap_percent == 130
    assert layout.lyric_line_gap_percent == 140
    assert layout.lyric_note_gap_percent == 150


def test_clef_key_time_locator_matches_injected_ids() -> None:
    """方案 A：Audiveris 注入的 id 能被 _matching_elements 子串匹配命中"""
    xml = """<score-partwise><part id="P1">
      <measure number="1"><attributes>
        <clef id="c-s1-i236"><sign>F</sign><line>4</line></clef>
        <key id="k-s1-i105"><fifths>2</fifths></key>
        <time id="t-s1-i87"><beats>4</beats><beat-type>4</beat-type></time>
      </attributes>
      <note id="st__n-s1-i50"><pitch><step>G</step><octave>2</octave></pitch><duration>1</duration></note>
      </measure>
    </part></score-partwise>"""
    entities = {
        "clef": _entity("clef", "clef", "c-s1-i236"),
        "key": _entity("key", "key", "k-s1-i105"),
        "time": _entity("time", "time-whole", "t-s1-i87"),
    }

    corrected = ET.fromstring(apply_deletions(xml, ["clef", "key", "time"], entities))

    assert not list(corrected.iter("clef"))
    assert not list(corrected.iter("key"))
    assert not list(corrected.iter("time"))
    note = next(corrected.iter("note"))
    assert note.find("pitch/step").text == "E"
    assert note.find("pitch/octave").text == "4"


def test_extract_entities_includes_structural_when_in_source_map(
    tmp_path: Path,
) -> None:
    """方案 A：source-link-map 含结构标记时，extract_entities 能合并返回"""
    omr = tmp_path / "score.omr"
    sheet_xml = """<sheet><picture width="1000" height="1400"/><inters>
      <clef id="236" shape="F_CLEF"><bounds x="10" y="20" w="30" h="40"/></clef>
      <key id="105" shape="KEY_SHARP_2"><bounds x="50" y="20" w="20" h="40"/></key>
      <time-whole id="87" shape="TIME_FOUR_FOUR"><bounds x="80" y="20" w="25" h="40"/></time-whole>
    </inters></sheet>"""
    with ZipFile(omr, "w") as archive:
        archive.writestr("book/sheet#1/sheet#1.xml", sheet_xml)
    source_map = SourceMap(
        sheets=[
            SourceMapSheet(
                sheet_index=1,
                width=1000,
                height=1400,
                overlay_file="overlay.png",
                elements=[
                    SourceElement(
                        source_id="s1:i236",
                        inter_id=236,
                        shape="F_CLEF",
                        grade=0.9,
                        bounds=BoundingBox(x=10, y=20, width=30, height=40),
                        hit_path="M10 20h30v40z",
                        musicxml_locator=MusicXmlLocator(contains="c-s1-i236"),
                    ),
                    SourceElement(
                        source_id="s1:i105",
                        inter_id=105,
                        shape="KEY_SHARP_2",
                        grade=0.9,
                        bounds=BoundingBox(x=50, y=20, width=20, height=40),
                        hit_path="M50 20h20v40z",
                        musicxml_locator=MusicXmlLocator(contains="k-s1-i105"),
                    ),
                    SourceElement(
                        source_id="s1:i87",
                        inter_id=87,
                        shape="TIME_FOUR_FOUR",
                        grade=0.9,
                        bounds=BoundingBox(x=80, y=20, width=25, height=40),
                        hit_path="M80 20h25v40z",
                        musicxml_locator=MusicXmlLocator(contains="t-s1-i87"),
                    ),
                ],
            )
        ]
    )

    sheets = extract_entities(omr, source_map)

    assert len(sheets) == 1
    tags = sorted(entity.tag for entity in sheets[0].entities)
    assert tags == ["clef", "key", "time-whole"]


def test_extract_entities_uses_omr_key_shape_when_source_map_is_unknown(
    tmp_path: Path,
) -> None:
    omr = tmp_path / "score.omr"
    sheet_xml = """<sheet><picture width="1000" height="1400"/><inters>
      <key id="105" fifths="2"><bounds x="50" y="20" w="20" h="40"/></key>
    </inters></sheet>"""
    with ZipFile(omr, "w") as archive:
        archive.writestr("book/sheet#1/sheet#1.xml", sheet_xml)
    source_map = SourceMap(
        sheets=[
            SourceMapSheet(
                sheet_index=1,
                width=1000,
                height=1400,
                overlay_file="overlay.png",
                elements=[
                    SourceElement(
                        source_id="s1:i105",
                        inter_id=105,
                        shape="null",
                        grade=0.9,
                        bounds=BoundingBox(x=50, y=20, width=20, height=40),
                        hit_path="M50 20h20v40z",
                        musicxml_locator=MusicXmlLocator(contains="k-s1-i105"),
                    )
                ],
            )
        ]
    )

    entity = extract_entities(omr, source_map)[0].entities[0]

    assert entity.shape == "KEY_SHARP_2"
    assert entity.candidates == (("KEY_SHARP_2", 0.9, "audiveris_inter_grade"),)
