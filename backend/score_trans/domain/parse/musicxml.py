"""从 MusicXML 文档还原乐谱，跨页继承调拍并保留原始声部归属。"""

from __future__ import annotations
from ...models.score import TextBlock
from .syntax.range_marks import link_ranges
from .xml.chord_ties import split_chord_ties

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from fractions import Fraction

from ...models.common.types import (
    InstrumentProfile,
    normalize_instrument_profile,
)
from ...models.score import (
    DocumentState,
    JianpuScore,
)
from ...utils.safe_xml import safe_xml_fromstring
from ..notation.constants import (
    KEY_TO_TONIC,
)
from ..omr.staff_pair import restore_staff_pair
from ..xml_utils import (
    _namespace,
    _q,
    _text,
)
from .xml.part_attributes import PartContext
from .xml.parts import _extract_part_names, _parse_single_part, _split_part_by_staff
from .xml.rests import _read_multi_rest_groups
from .xml.structure import (
    _PageDeclarations,
    _extract_instrument_profile,
    _extract_title,
    _page_declarations,
)


@dataclass(slots=True)
class _ParseSetup:
    ns: str
    target_key: str
    title: str | None
    instrument_profile: InstrumentProfile
    declarations: dict[str, _PageDeclarations]
    part_names: dict[str, str]


def _part_context(
    setup: _ParseSetup,
    division_key: str,
    page_start: DocumentState,
    part_state: DocumentState,
    part_index: int,
) -> PartContext:
    return PartContext(
        setup.ns,
        setup.target_key,
        setup.title,
        setup.instrument_profile,
        setup.declarations,
        division_key in page_start.divisions_by_part,
        division_key,
        part_state,
        part_index,
    )


def _parse_parts(
    xml_parts: list[ET.Element],
    setup: _ParseSetup,
    document_state: DocumentState,
    page_start: DocumentState,
    lyric_positions: dict[str, list[TextBlock]],
) -> tuple[list[JianpuScore], DocumentState, dict[str, int]]:
    raw_scores: list[JianpuScore] = []
    part_divisions = dict(page_start.divisions_by_part)
    reference_end = page_start
    reference_length = -1
    for part_index, part_element in enumerate(xml_parts, start=1):
        part_id = part_element.get("id", "")
        division_key = part_id or str(part_index)
        part_state = replace(
            page_start.part_states.get(division_key, page_start),
            divisions=part_divisions.get(division_key, page_start.divisions),
        )
        score = _parse_single_part(
            part_element,
            _part_context(setup, division_key, page_start, part_state, part_index),
        )
        part_divisions[division_key] = part_state.divisions
        document_state.part_states = {
            **document_state.part_states,
            division_key: part_state,
        }
        if len(score.measures) > reference_length:
            reference_end = part_state
            reference_length = len(score.measures)
        _restore_lyric_positions(score, lyric_positions, part_index)
        score.part_name = setup.part_names.get(part_id, "")
        score.musicxml_part_id = division_key
        raw_scores.append(score)
    return raw_scores, reference_end, part_divisions


def musicxml_to_scores(
    xml_text: str,
    target_key: str = "C",
    title: str | None = None,
    instrument_profile: InstrumentProfile | None = None,
    *,
    document_state: DocumentState | None = None,
) -> list[JianpuScore]:
    document_state = document_state or DocumentState()
    if target_key != "auto" and target_key not in KEY_TO_TONIC:
        raise ValueError(f"不支持的简谱调：{target_key}")

    root = safe_xml_fromstring(
        xml_text,
        source="MusicXML",
        allow_musicxml_doctype=True,
    )
    ns = _namespace(root.tag)
    xml_parts = root.findall(_q(ns, "part"))
    if not xml_parts:
        resolved = "C" if target_key == "auto" else target_key
        return [JianpuScore(title=title, target_key=resolved)]

    extracted_title = title or _extract_title(root, ns)
    profile = (
        normalize_instrument_profile(instrument_profile)
        if instrument_profile
        else _extract_instrument_profile(root, ns)
    )
    part_names = _extract_part_names(root, ns)

    declarations = _page_declarations(xml_parts, ns)
    page_start = replace(document_state)
    lyric_positions = _extract_lyric_positions(root, ns)
    setup = _ParseSetup(
        ns,
        target_key,
        extracted_title,
        profile,
        declarations,
        part_names,
    )
    raw_scores, reference_end, part_divisions = _parse_parts(
        xml_parts, setup, document_state, page_start, lyric_positions
    )

    document_state.key = reference_end.key
    document_state.beats = reference_end.beats
    document_state.beat_type = reference_end.beat_type
    document_state.tempo = reference_end.tempo
    document_state.tempo_explicit = reference_end.tempo_explicit
    document_state.divisions = reference_end.divisions
    document_state.divisions_by_part = part_divisions

    return _physical_staves(root, ns, xml_parts, raw_scores)


def _valid_group_number(value: object) -> bool:
    # JSON 布尔值在 Python 中也属于 int，但不表示组号。
    return value is None or (type(value) is int and value >= 0)


def _restore_groups(root: ET.Element, ns: str, scores: list[JianpuScore]) -> None:
    field = root.find(
        f".//{_q(ns, 'miscellaneous-field')}[@name='score-trans-part-groups']"
    )
    if field is None or not field.text:
        return
    try:
        values = json.loads(field.text)
    except ValueError:
        return
    if not isinstance(values, list) or len(values) != len(scores):
        return
    if all(_valid_group_number(v) for v in values):
        for score, value in zip(scores, values, strict=True):
            score.part_group = value


def _physical_staves(
    root: ET.Element,
    ns: str,
    xml_parts: list[ET.Element],
    raw_scores: list[JianpuScore],
) -> list[JianpuScore]:
    """统一还原谱表归属，再为预览、校正和导出分配相同的分谱索引。"""
    final_scores: list[JianpuScore] = []
    for index, raw_score in enumerate(raw_scores, start=1):
        if not raw_score.part_name:
            raw_score.part_name = f"声部{index}"
        staff_scores = _split_part_by_staff(raw_score)
        final_scores.extend(staff_scores)

    restore_staff_pair(root, ns, final_scores)
    _read_multi_rest_groups(xml_parts, ns, final_scores)
    part_count = len(final_scores)
    for index, score in enumerate(final_scores):
        score.part_index = index
        score.part_count = part_count
        split_chord_ties(score.measures)
        link_ranges(score.measures, from_xml=True)

    _restore_groups(root, ns, final_scores)
    return final_scores


def _extract_lyric_positions(root: ET.Element, ns: str) -> list[dict[str, object]]:
    for field in root.findall(f".//{_q(ns, 'miscellaneous-field')}"):
        if field.get("name") != "score-trans-lyric-positions":
            continue
        try:
            payload = json.loads(_text(field) or "[]")
        except json.JSONDecodeError:
            return []
        return (
            [item for item in payload if isinstance(item, dict)]
            if isinstance(payload, list)
            else []
        )
    return []


def _lyric_block(
    score: JianpuScore,
    measure_index: int,
    matched_for_measure: set[int],
    text: str,
    verse: int,
) -> TextBlock | None:
    block_index = next(
        (
            index
            for index, block in enumerate(score.measures[measure_index].text_blocks)
            if index not in matched_for_measure
            and block.role == "lyric"
            and block.text == text
            and (block.lyric_verse or 1) == verse
        ),
        None,
    )
    block = (
        score.measures[measure_index].text_blocks[block_index]
        if block_index is not None
        else None
    )
    if block_index is not None:
        matched_for_measure.add(block_index)
    return block


def _restore_lyric_positions(
    score: JianpuScore, lyric_positions: list[dict[str, object]], part_index: int
) -> None:
    matched_position_blocks: dict[int, set[int]] = {}
    for item in lyric_positions:
        if item.get("part") != part_index:
            continue
        measure_index = int(item.get("measure", 0)) - 1
        if not 0 <= measure_index < len(score.measures):
            continue
        start_value = item.get("start")
        if not isinstance(start_value, list) or len(start_value) != 2:
            continue
        start = Fraction(int(start_value[0]), int(start_value[1]))
        duration_value = item.get("duration")
        duration = (
            Fraction(int(duration_value[0]), int(duration_value[1]))
            if isinstance(duration_value, list) and len(duration_value) == 2
            else None
        )
        text = str(item.get("text", ""))
        verse = int(item.get("verse", 1))
        matched_for_measure = matched_position_blocks.setdefault(measure_index, set())
        block = _lyric_block(score, measure_index, matched_for_measure, text, verse)
        if block is not None:
            block.start = start
            block.duration = duration
