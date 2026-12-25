"""按分谱写入乐器与谱表，每个小节独立计算游标。"""

from __future__ import annotations
from ...models.score import Measure, TextBlock

import json
import xml.etree.ElementTree as ET
from fractions import Fraction
from math import lcm

from ...models.common.types import normalize_instrument_profile
from ...models.score import (
    JianpuScore,
)
from ..notation.constants import (
    KEY_TO_FIFTHS,
)
from ..notation.measure_meter import effective_meter
from .xml.notes import complete_syllables
from .xml.grand_staff import combine_staves, group_staves
from .xml.directions import (
    _append_barline_xml,
    _append_print_xml,
    _measure_direction_blocks,
)
from .xml.harmony import measure_chord_blocks
from .xml.timeline import _append_measure_timeline


def scores_to_musicxml(
    scores: list[JianpuScore],
    title: str | None = None,
) -> str:
    groups = group_staves(scores or [JianpuScore()])
    rendered_scores = [combine_staves(group) for group in groups]
    first_score = rendered_scores[0]
    instrument_profile = normalize_instrument_profile(first_score.instrument_profile)
    root = ET.Element("score-partwise", {"version": "4.0"})
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = (
        title if title is not None else first_score.title
    ) or "Jianpu Import"
    identification = ET.SubElement(root, "identification")
    miscellaneous = ET.SubElement(identification, "miscellaneous")
    profile_field = ET.SubElement(
        miscellaneous,
        "miscellaneous-field",
        {"name": "score-trans-instrument-profile"},
    )
    profile_field.text = instrument_profile
    if any(score.part_group is not None for score in scores):
        ET.SubElement(
            miscellaneous, "miscellaneous-field", {"name": "score-trans-part-groups"}
        ).text = json.dumps([score.part_group for score in scores])
    _write_positions(miscellaneous, rendered_scores)
    _part_list(root, rendered_scores)

    for index, score in enumerate(rendered_scores, start=1):
        part = ET.SubElement(root, "part", {"id": f"P{index}"})
        _append_score_measures(
            part, score, emit_tempo_map=index == 1, staff_count=len(groups[index - 1])
        )

        complete_syllables(part)

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        root, encoding="unicode"
    )


def _score_part_name(score: JianpuScore) -> str:
    if score.part_name:
        return score.part_name
    instrument_profile = normalize_instrument_profile(score.instrument_profile)
    return {
        "erhu": "Erhu",
        "ruan": "Ruan",
        "guzheng": "Guzheng",
    }.get(instrument_profile, "Music")


def _append_clef(
    attrs: ET.Element, sign: str, line: int, number: str | None = None
) -> None:
    clef = ET.SubElement(attrs, "clef", {"number": number} if number else {})
    ET.SubElement(clef, "sign").text = sign
    ET.SubElement(clef, "line").text = str(line)


def _measure_write_context(
    part: ET.Element,
    index: int,
    source_measure: Measure,
    score: JianpuScore,
    previous_tempo: int | None,
) -> tuple[ET.Element, str, tuple[int, int], int | None]:
    attributes = {
        "number": str(index),
        "implicit": "yes" if source_measure.implicit else "no",
    }
    measure = ET.SubElement(part, "measure", attributes)
    _append_print_xml(measure, source_measure)
    measure_key = getattr(source_measure, "target_key", score.target_key)
    measure_time = effective_meter(source_measure)
    measure_tempo = (
        source_measure.tempo
        if source_measure.tempo is not None
        else (score.tempo if index == 1 else previous_tempo)
    )
    return measure, measure_key, measure_time, measure_tempo


def _append_score_measures(
    part: ET.Element,
    score: JianpuScore,
    *,
    emit_tempo_map: bool,
    staff_count: int,
) -> None:
    divisions = _score_divisions(score)
    previous_key: str | None = None
    previous_time: tuple[int, int] | None = None
    previous_tempo: int | None = None
    for index, source_measure in enumerate(score.measures, start=1):
        measure, measure_key, measure_time, measure_tempo = _measure_write_context(
            part, index, source_measure, score, previous_tempo
        )
        measure_beats, measure_beat_type = measure_time
        if (
            index == 1
            or measure_key != previous_key
            or measure_time != previous_time
            or source_measure.multi_rest_count > 1
        ):
            attrs = ET.SubElement(measure, "attributes")
            if index == 1:
                ET.SubElement(attrs, "divisions").text = str(divisions)
            if index == 1 or measure_key != previous_key:
                key = ET.SubElement(attrs, "key")
                ET.SubElement(key, "fifths").text = str(
                    KEY_TO_FIFTHS.get(measure_key, 0)
                )
            if index == 1 or measure_time != previous_time:
                time = ET.SubElement(attrs, "time")
                ET.SubElement(time, "beats").text = str(measure_beats)
                ET.SubElement(time, "beat-type").text = str(measure_beat_type)
            if index == 1:
                if staff_count > 1:
                    ET.SubElement(attrs, "staves").text = str(staff_count)
                    for number, (sign, line) in score.clefs_by_staff.items():
                        _append_clef(attrs, sign, line, number)
                else:
                    _append_clef(attrs, score.clef_sign or "G", score.clef_line or 2)
            if source_measure.multi_rest_count > 1:
                style = ET.SubElement(attrs, "measure-style")
                ET.SubElement(style, "multiple-rest").text = str(
                    source_measure.multi_rest_count
                )
            previous_key = measure_key
            previous_time = measure_time
        direction_blocks = _measure_directions(
            score,
            source_measure,
            index,
            measure_tempo if index == 1 or measure_tempo != previous_tempo else None,
            emit_tempo_map,
        )
        _append_measure_timeline(
            measure,
            source_measure,
            direction_blocks,
            measure_key,
            divisions,
            chord_blocks=measure_chord_blocks(source_measure),
        )
        _append_barline_xml(measure, source_measure)
        previous_tempo = measure_tempo


def _score_divisions(score: JianpuScore) -> int:
    divisions = 8
    for measure in score.measures:
        for event in measure.events:
            divisions = lcm(divisions, event.duration.denominator)
            if event.start is not None:
                divisions = lcm(divisions, event.start.denominator)
        for block in measure.text_blocks:
            if block.start is not None:
                divisions = lcm(divisions, block.start.denominator)
    for block in score.text_blocks:
        if block.start is not None:
            divisions = lcm(divisions, block.start.denominator)
    return max(1, divisions)


def _lyric_position(
    score_index: int,
    measure_index: int,
    block: TextBlock,
    lyric_positions: list[dict[str, object]],
) -> None:
    lyric_positions.append(
        {
            "part": score_index,
            "measure": measure_index,
            "verse": block.lyric_verse or 1,
            "text": block.text,
            "start": [
                (block.start or Fraction(0)).numerator,
                (block.start or Fraction(0)).denominator,
            ],
            "duration": [
                block.duration.numerator,
                block.duration.denominator,
            ]
            if block.duration is not None
            else None,
        }
    )


def _write_positions(
    miscellaneous: ET.Element, rendered_scores: list[JianpuScore]
) -> None:
    lyric_positions: list[dict[str, object]] = []
    for score_index, score in enumerate(rendered_scores, start=1):
        _score_positions(score, score_index, lyric_positions)
    if lyric_positions:
        ET.SubElement(
            miscellaneous,
            "miscellaneous-field",
            {"name": "score-trans-lyric-positions"},
        ).text = json.dumps(lyric_positions, ensure_ascii=False, separators=(",", ":"))


def _part_list(root: ET.Element, rendered_scores: list[JianpuScore]) -> None:
    part_list = ET.SubElement(root, "part-list")
    for index, score in enumerate(rendered_scores, start=1):
        score_part = ET.SubElement(
            part_list,
            "score-part",
            {"id": f"P{index}"},
        )
        ET.SubElement(score_part, "part-name").text = _score_part_name(score)


def _score_positions(
    score: JianpuScore, score_index: int, lyric_positions: list[dict[str, object]]
) -> None:
    for measure_index, measure in enumerate(score.measures, start=1):
        for block in measure.text_blocks:
            if block.role != "lyric" or block.bbox is not None:
                continue
            _lyric_position(score_index, measure_index, block, lyric_positions)


def _measure_directions(
    score: JianpuScore,
    source_measure: Measure,
    index: int,
    tempo: int | None,
    emit_tempo_map: bool,
) -> list[TextBlock]:
    direction_blocks = _measure_direction_blocks(
        score,
        source_measure,
        measure_index=index,
        tempo=tempo if emit_tempo_map else None,
        allow_tempo=emit_tempo_map,
    )
    return direction_blocks
