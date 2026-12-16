"""按分谱读取小节，并将大谱表拆成带来源编号的内部谱表。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.common.types import InstrumentProfile
from ....models.score import (
    Beat,
    DocumentState,
    Event,
    JianpuScore,
    Measure,
    TextBlock,
)
from ....utils.warnings import localized_warning
from ...notation.constants import (
    FIFTHS_TO_KEY,
)
from ...xml_utils import (
    _q,
    _text,
)
from .events import _read_measure_events
from .structure import (
    _declared_meter,
    _display_measure_number,
    _PageDeclarations,
    _read_measure_structure,
)
from .tuplet_spans import TupletState

logger = logging.getLogger(__name__)


def _parse_single_part(
    part: ET.Element,
    ns: str,
    target_key: str,
    extracted_title: str,
    instrument_profile: InstrumentProfile,
    *,
    document_state: DocumentState,
    declarations: _PageDeclarations,
    has_prior_divisions: bool,
) -> JianpuScore:
    follow_modulation = target_key == "auto"
    score = JianpuScore(
        title=extracted_title,
        target_key=document_state.key if follow_modulation else target_key,
        beats=document_state.beats,
        beat_type=document_state.beat_type,
        instrument_profile=instrument_profile,
    )
    if extracted_title:
        score.text_blocks.append(TextBlock(text=extracted_title, role="title"))
    current_key = document_state.key
    current_beats = document_state.beats
    current_beat_type = document_state.beat_type
    divisions = document_state.divisions
    current_tempo = document_state.tempo
    tuplets = TupletState.from_part(part, ns)

    for index, xml_measure in enumerate(part.findall(_q(ns, "measure")), start=1):
        measure_tempo = declarations.tempos.get(index)
        if measure_tempo is not None:
            current_tempo = measure_tempo
            document_state.tempo_explicit = True
        if index == 1 and document_state.tempo_explicit:
            score.tempo = current_tempo
        attrs = xml_measure.find(_q(ns, "attributes"))
        meter = declarations.meters.get(index)
        next_key = declarations.keys.get(index)
        if not has_prior_divisions:
            divisions = declarations.divisions.get(index, divisions)
        if attrs is not None:
            local_divisions = _text(attrs.find(_q(ns, "divisions")))
            if local_divisions:
                divisions = int(local_divisions)
                has_prior_divisions = True
            fifths = _text(attrs.find(f"{_q(ns, 'key')}/{_q(ns, 'fifths')}"))
            if fifths is not None:
                next_key = FIFTHS_TO_KEY.get(int(fifths), "C")
            meter = _declared_meter(attrs, ns) or meter
            # 读取谱号（首小节生效，用于回写 MusicXML 时还原）
            if index == 1:
                for clef_el in attrs.findall(_q(ns, "clef")):
                    number = clef_el.get("number") or "1"
                    sign = _text(clef_el.find(_q(ns, "sign")))
                    line_text = _text(clef_el.find(_q(ns, "line")))
                    line = int(line_text) if line_text else None
                    if sign:
                        score.clefs_by_staff[number] = (sign, line)
                        if score.clef_sign is None or number == "1":
                            score.clef_sign = sign
                            score.clef_line = line
        if next_key is not None:
            if index > 1 and next_key != current_key:
                number = xml_measure.get("number", str(index))
                if follow_modulation:
                    logger.info(
                        "小节 %s 跟随曲中转调：%s -> %s", number, current_key, next_key
                    )
                else:
                    localized_warning(
                        logger,
                        "warning.keyChange",
                        "小节 %s 检测到中途调号变化：%s -> %s；目标简谱调保持 %s",
                        measure=number,
                        old=current_key,
                        new=next_key,
                        target=target_key,
                    )
            current_key = next_key
        if meter is not None:
            current_beats, current_beat_type = meter
        score.source_key = current_key
        if index == 1:
            score.beats, score.beat_type = current_beats, current_beat_type
            if follow_modulation:
                score.target_key = current_key

        display_number = _display_measure_number(xml_measure, index)
        effective_target = current_key if follow_modulation else target_key
        measure = Measure(
            source_number=xml_measure.get("number", str(index)),
            display_number=display_number,
            duration=Fraction(current_beats * 4, current_beat_type),
            beats_per_measure=current_beats,
            beat_type=current_beat_type,
            tempo=current_tempo,
            tempo_declared=measure_tempo is not None,
            source_key=current_key,
            target_key=effective_target,
        )
        measure.text_blocks.append(
            TextBlock(
                text=str(display_number),
                role="measure_number",
                measure_number=display_number,
            )
        )
        _read_measure_structure(xml_measure, ns, measure)
        _read_measure_events(
            xml_measure,
            ns,
            divisions,
            effective_target,
            measure,
            tuplets,
        )
        _normalize_measure(measure, current_beats, current_beat_type)
        score.measures.append(measure)

    _restore_slide_directions(score)
    document_state.key = current_key
    document_state.beats = current_beats
    document_state.beat_type = current_beat_type
    document_state.tempo = current_tempo
    document_state.divisions = divisions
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
        for measure in score.measures:
            staff_events = [
                event
                for event in measure.events
                if event.staff == staff
                or (event.staff is None and not event.generated and staff_index == 0)
            ]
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
            )
            staff_measure.events = staff_events
            staff_measure.text_blocks = [
                block
                for block in measure.text_blocks
                if block.role != "lyric"
                and (block.staff is None or block.staff == staff)
            ]
            _normalize_measure(
                staff_measure,
                staff_measure.beats_per_measure,
                staff_measure.beat_type,
                pad_empty=True,
            )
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


def _normalize_measure(
    measure: Measure,
    beats: int,
    beat_type: int,
    *,
    pad_empty: bool = False,
) -> None:
    target = Fraction(beats * 4, beat_type)
    actual = measure.span_duration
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
        else:
            measure.validation_errors.append(f"小节少拍：实际 {actual}，目标 {target}")
    elif actual > target:
        measure.validation_errors.append(f"小节超拍：实际 {actual}，目标 {target}")

    beat_duration = Fraction(4, beat_type)
    measure.duration = target
    measure.beats_per_measure = beats
    measure.beat_type = beat_type
    measure.beats = [
        Beat(index=index + 1, duration=beat_duration, start=index * beat_duration)
        for index in range(beats)
    ]
    cursor = Fraction(0, 1)
    for event in measure.events:
        if event.start is None:
            event.start = cursor
        beat_index = min(beats - 1, max(0, int(event.start / beat_duration)))
        measure.beats[beat_index].events.append(event)
        cursor = event.start + event.duration
