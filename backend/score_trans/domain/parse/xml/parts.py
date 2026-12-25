"""按分谱读取小节，并将大谱表拆成带来源编号的内部谱表。"""

from __future__ import annotations
from .part_attributes import PartContext, _start_part, _update_attributes, _new_measure

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Beat,
    DocumentState,
    Event,
    JianpuScore,
    Measure,
    TextBlock,
)
from ...xml_utils import (
    _q,
    _text,
)
from .events import _read_measure_events
from .structure import (
    _PageDeclarations,
    _read_measure_structure,
)
from .tuplet_spans import TupletState

logger = logging.getLogger(__name__)


def _is_implicit_measure(
    xml_measure: ET.Element, index: int, measure_count: int
) -> bool:
    return xml_measure.get("implicit", "").lower() != "no" and index in {
        1,
        measure_count,
    }


def _parse_single_part(part: ET.Element, context: PartContext) -> JianpuScore:
    ns, target_key = context.ns, context.target_key
    extracted_title, instrument_profile = context.title, context.instrument_profile
    declarations = context.declarations.get(context.part_id, _PageDeclarations())
    follow_modulation = target_key == "auto"
    state = context.state or DocumentState()
    score = JianpuScore(
        title=extracted_title,
        target_key=state.key if follow_modulation else target_key,
        beats=state.beats,
        beat_type=state.beat_type,
        instrument_profile=instrument_profile,
    )
    if extracted_title:
        score.text_blocks.append(TextBlock(text=extracted_title, role="title"))

    tuplets = TupletState.from_part(part, ns)

    xml_measures = part.findall(_q(ns, "measure"))
    for index, xml_measure in enumerate(xml_measures, start=1):
        measure_tempo = declarations.tempos.get(index)
        _update_attributes(context, xml_measure, index, state, score)
        if index == 1:
            _start_part(score, state, follow_modulation)
        score.source_key = state.key

        measure = _new_measure(
            xml_measure, index, context, state, measure_tempo is not None
        )
        _read_measure_structure(xml_measure, ns, measure)
        context.index = index
        _read_measure_events(xml_measure, context, measure, tuplets)
        measure.implicit |= _is_implicit_measure(xml_measure, index, len(xml_measures))
        _normalize_measure(measure, measure.beats_per_measure, measure.beat_type)
        score.measures.append(measure)

    _restore_slide_directions(score)

    return score


def _extract_part_names(root: ET.Element, ns: str) -> dict[str, str]:
    names: dict[str, str] = {}
    for score_part in root.findall(f"{_q(ns, 'part-list')}/{_q(ns, 'score-part')}"):
        part_id = score_part.get("id", "")
        part_name = _text(score_part.find(_q(ns, "part-name")))
        if part_name:
            names[part_id] = part_name.strip()
    return names


def _split_part_by_staff(score: JianpuScore) -> list[JianpuScore]:
    staff_values: set[str] = set()
    for measure in score.measures:
        for event in measure.events:
            if event.staff:
                staff_values.add(event.staff)
    if len(staff_values) <= 1:
        score.part_staff = next(iter(staff_values), None)
        return [score]

    sorted_staffs = sorted(staff_values, key=lambda s: int(s) if s.isdigit() else s)
    results: list[JianpuScore] = []
    for staff_index, staff in enumerate(sorted_staffs):
        staff_score = _staff_header(score, staff)
        for measure in score.measures:
            staff_measure = _filter_staff(measure, staff, staff_index)
            staff_score.measures.append(staff_measure)
        staff_score.part_staff = staff
        results.append(staff_score)
    return results if results else [score]


def _restore_slide_directions(score: JianpuScore) -> None:
    open_slide: Event | None = None
    for measure in score.measures:
        for event in measure.events:
            if event.slide_stop and open_slide is not None:
                _infer_slide_direction(open_slide, event)
                open_slide = None
            if event.slide_start:
                open_slide = event


def _infer_slide_direction(start: Event, stop: Event) -> None:
    if len(start.pitches) != 1 or len(stop.pitches) != 1:
        return
    start_rank = start.pitches[0].rank
    stop_rank = stop.pitches[0].rank
    if start_rank == stop_rank:
        return
    direction = "up" if stop_rank > start_rank else "down"
    start.slide_direction = direction
    stop.slide_direction = direction


def _validate_measure_span(
    measure: Measure,
    target: Fraction,
    actual: Fraction,
    *,
    pad_empty: bool,
    partial: bool,
) -> None:
    if actual < target:
        if pad_empty and actual == 0:
            measure.events.append(
                Event(
                    kind="rest",
                    duration=target - actual,
                    start=actual,
                    generated=True,
                    measure_rest=True,
                )
            )
        elif not partial:
            measure.validation_errors.append(f"小节少拍：实际 {actual}，目标 {target}")
    elif actual > target:
        measure.validation_errors.append(f"小节超拍：实际 {actual}，目标 {target}")


def _normalize_measure(
    measure: Measure,
    beats: int,
    beat_type: int,
    *,
    pad_empty: bool = False,
    preserve_span: bool = False,
) -> None:
    full_target = Fraction(beats * 4, beat_type)
    actual = measure.span_duration
    partial = measure.implicit and actual <= full_target
    target = (measure.duration if preserve_span else actual) if partial else full_target
    _validate_measure_span(
        measure, target, actual, pad_empty=pad_empty, partial=partial
    )
    measure.beats_per_measure = beats
    measure.beat_type = beat_type
    beat_duration = Fraction(4, measure.beat_type)
    measure.duration = target
    measure.beats = [
        Beat(index=index + 1, duration=beat_duration, start=index * beat_duration)
        for index in range(measure.beats_per_measure)
    ]
    cursor = Fraction(0, 1)
    for event in measure.events:
        if event.start is None:
            event.start = cursor
        beat_index = min(
            measure.beats_per_measure - 1, max(0, int(event.start / beat_duration))
        )
        measure.beats[beat_index].events.append(event)
        cursor = event.start + event.duration


def _staff_header(score: JianpuScore, staff: str) -> JianpuScore:
    staff_score = JianpuScore(
        title=score.title,
        target_key=score.target_key,
        source_key=score.source_key,
        beats=score.beats,
        beat_type=score.beat_type,
        tempo=score.tempo,
        instrument_profile=score.instrument_profile,
        part_name=score.part_name,
        musicxml_part_id=score.musicxml_part_id,
    )
    # 按 staff 分配谱号；无对应记录时回退到 part 级谱号
    staff_clef = score.clefs_by_staff.get(staff)
    if staff_clef:
        staff_score.clef_sign, staff_score.clef_line = staff_clef
    else:
        staff_score.clef_sign = score.clef_sign
        staff_score.clef_line = score.clef_line
    staff_score.clefs_by_staff = dict(score.clefs_by_staff)
    return staff_score


def _staff_measure(measure: Measure) -> Measure:
    staff_measure = Measure(
        source_number=measure.source_number,
        display_number=measure.display_number,
        duration=measure.duration,
        beats_per_measure=measure.beats_per_measure,
        beat_type=measure.beat_type,
        tempo=measure.tempo,
        tempo_declared=measure.tempo_declared,
        source_key=measure.source_key,
        target_key=measure.target_key,
        repeat_start=measure.repeat_start,
        repeat_end=measure.repeat_end,
        repeat_count=measure.repeat_count,
        ending_start=measure.ending_start,
        ending_resume=measure.ending_resume,
        ending_stop=measure.ending_stop,
        ending_discontinue=measure.ending_discontinue,
        section_end=measure.section_end,
        new_page=measure.new_page,
        new_system=measure.new_system,
        source_page_index=measure.source_page_index,
        implicit=measure.implicit,
    )
    return staff_measure


def _filter_staff(measure: Measure, staff: str, staff_index: int) -> Measure:
    staff_events = [
        event
        for event in measure.events
        if event.staff == staff
        or (event.staff is None and not event.generated and staff_index == 0)
    ]
    staff_measure = _staff_measure(measure)
    staff_measure.events = staff_events
    staff_measure.text_blocks = [
        block
        for block in measure.text_blocks
        if _block_on_staff(block, staff, staff_index)
    ]
    _normalize_measure(
        staff_measure,
        staff_measure.beats_per_measure,
        staff_measure.beat_type,
        pad_empty=True,
        preserve_span=staff_measure.implicit,
    )
    return staff_measure


def _block_on_staff(block: TextBlock, staff: str, staff_index: int) -> bool:
    if block.role == "lyric":
        return False
    if block.role == "chord" and block.staff is None:
        return staff_index == 0
    return block.staff is None or block.staff == staff
