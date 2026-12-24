from __future__ import annotations
from dataclasses import dataclass
import logging
import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .events import _MeasureReader
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .events import _MeasureReader
from ....models.common.types import InstrumentProfile
from ....models.score import (
    DocumentState,
    JianpuScore,
    Measure,
    TextBlock,
)
from ....utils.warnings import localized_warning
from ...xml_utils import (
    _q,
    _text,
)
from .structure import (
    _declared_meter,
    _display_measure_number,
    _fifths_to_key,
    _measure_start_attributes,
    _PageDeclarations,
    _safe_positive_int,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PartContext:
    ns: str
    target_key: str
    title: str
    instrument_profile: InstrumentProfile
    declarations: dict[str, _PageDeclarations]
    has_prior_divisions: bool
    part_id: str
    state: DocumentState | None = None
    index: int = 0


def _read_clefs(attrs: ET.Element, ns: str, score: JianpuScore) -> None:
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


def _report_modulation(
    xml_measure: ET.Element,
    index: int,
    current_key: str,
    next_key: str,
    target_key: str,
) -> None:
    follow_modulation = target_key == "auto"
    number = xml_measure.get("number", str(index))
    if follow_modulation:
        logger.info("小节 %s 跟随曲中转调：%s -> %s", number, current_key, next_key)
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


def _start_part(
    score: JianpuScore, state: DocumentState, follow_modulation: bool
) -> None:
    if state.tempo_explicit:
        score.tempo = state.tempo
    score.beats, score.beat_type = state.beats, state.beat_type
    if follow_modulation:
        score.target_key = state.key


def _update_attributes(
    context: PartContext,
    xml_measure: ET.Element,
    index: int,
    state: DocumentState,
    score: JianpuScore,
) -> None:
    ns = context.ns
    declarations = context.declarations.get(context.part_id, _PageDeclarations())
    if (tempo := declarations.tempos.get(index)) is not None:
        state.tempo = tempo
        state.tempo_explicit = True
    meter = declarations.meters.get(index)
    next_key = declarations.keys.get(index)
    if not context.has_prior_divisions:
        state.divisions = declarations.divisions.get(
            index, declarations.default_divisions
        )
    for attrs in _measure_start_attributes(xml_measure, ns):
        _read_divisions(attrs, context, state)
        fifths = _text(attrs.find(f"{_q(ns, 'key')}/{_q(ns, 'fifths')}"))
        key = _fifths_to_key(fifths, part_id=context.part_id, measure_index=index)
        if key is not None:
            next_key = key
        meter = (
            _declared_meter(attrs, ns, part_id=context.part_id, measure_index=index)
            or meter
        )
        if index == 1:
            _read_clefs(attrs, ns, score)
    if next_key is not None:
        if _is_modulation(index, next_key, state):
            _report_modulation(
                xml_measure, index, state.key, next_key, context.target_key
            )
        state.key = next_key
    if meter is not None:
        state.beats, state.beat_type = meter


def _is_modulation(index: int, key: str, state: DocumentState) -> bool:
    return index > 1 and key != state.key


def _read_divisions(
    attrs: ET.Element, context: PartContext, state: DocumentState
) -> None:
    raw = _text(attrs.find(_q(context.ns, "divisions")))
    if raw is None:
        return
    local = _safe_positive_int(raw)
    if local is None:
        localized_warning(
            logger,
            "warning.invalidDivisions",
            "分谱 %s 的 divisions=%s 无效，沿用前一个时值单位",
            part=context.part_id,
            value=raw,
        )
        return
    state.divisions = local
    context.has_prior_divisions = True


def _read_mid_measure_attributes(reader: _MeasureReader, attrs: ET.Element) -> None:
    """Apply mid-measure declarations only to following measures."""
    if not reader.saw_note:
        return
    assert reader.context is not None and reader.state is not None
    _read_divisions(attrs, reader.context, reader.state)
    reader.divisions = reader.state.divisions
    fifths = _text(attrs.find(f"{_q(reader.ns, 'key')}/{_q(reader.ns, 'fifths')}"))
    key = _fifths_to_key(
        fifths, part_id=reader.context.part_id, measure_index=reader.index
    )
    meter = _declared_meter(
        attrs,
        reader.ns,
        part_id=reader.context.part_id,
        measure_index=reader.index,
    )
    if key is None and meter is None:
        return
    if key is not None:
        reader.state.key = key
    if meter is not None:
        reader.state.beats, reader.state.beat_type = meter
    if not reader.mid_notified:
        localized_warning(
            logger,
            "warning.midMeasureAttributes",
            "第 %s 小节中途调号或拍号变化在当前简谱中无法表示，已忽略小节内声明，仅从下一小节生效",
            measure=reader.measure.display_number,
        )
        reader.mid_notified = True


def _new_measure(
    xml_measure: ET.Element,
    index: int,
    context: PartContext,
    state: DocumentState,
    declared: bool,
) -> Measure:
    current_key, current_tempo = state.key, state.tempo
    current_beats, current_beat_type = state.beats, state.beat_type
    target_key = context.target_key
    follow_modulation = target_key == "auto"
    display_number = _display_measure_number(xml_measure, index)
    effective_target = current_key if follow_modulation else target_key
    measure = Measure(
        source_number=xml_measure.get("number", str(index)),
        display_number=display_number,
        duration=Fraction(current_beats * 4, current_beat_type),
        beats_per_measure=current_beats,
        beat_type=current_beat_type,
        tempo=current_tempo,
        tempo_declared=declared,
        source_key=current_key,
        target_key=effective_target,
        implicit=xml_measure.get("implicit", "").lower() == "yes",
    )
    measure.text_blocks.append(
        TextBlock(
            text=str(display_number),
            role="measure_number",
            measure_number=display_number,
        )
    )
    return measure
