"""按谱面声明读取调拍、速度、反复和小节编号。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from dataclasses import field as dataclass_field

from ....models.common.types import (
    SUPPORTED_INSTRUMENT_PROFILES,
    InstrumentProfile,
    normalize_instrument_profile,
)
from ....models.score import (
    Measure,
)
from ....utils.warnings import localized_warning
from ...notation.constants import (
    FIFTHS_TO_KEY,
)
from ...notation.endings import normalize_ending_number
from ...xml_utils import (
    _q,
    _text,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _PageDeclarations:
    meters: dict[int, tuple[int, int]] = dataclass_field(default_factory=dict)
    tempos: dict[int, int] = dataclass_field(default_factory=dict)
    keys: dict[int, str] = dataclass_field(default_factory=dict)
    divisions: dict[int, int] = dataclass_field(default_factory=dict)
    default_divisions: int = 1
    part_id: str = ""


def _safe_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_positive_int(value: str | None) -> int | None:
    parsed = _safe_int(value)
    return parsed if parsed is not None and parsed > 0 else None


def _fifths_to_key(raw: str | None, *, part_id: str, measure_index: int) -> str | None:
    """Invalid or out-of-range fifths keeps the part's previous key instead of C."""
    if raw is None:
        return None
    value = _safe_int(raw)
    key = FIFTHS_TO_KEY.get(value) if value is not None else None
    if key is None:
        localized_warning(
            logger,
            "warning.invalidFifths",
            "分谱 %s 小节 %s 的 fifths=%s 无效，沿用前一个调号",
            part=part_id,
            measure=measure_index,
            value=raw,
        )
    return key


def _declared_meter(
    attrs: ET.Element,
    ns: str,
    *,
    part_id: str = "",
    measure_index: int = 0,
) -> tuple[int, int] | None:
    raw_beats = _text(attrs.find(f"{_q(ns, 'time')}/{_q(ns, 'beats')}"))
    raw_type = _text(attrs.find(f"{_q(ns, 'time')}/{_q(ns, 'beat-type')}"))
    if raw_beats is None and raw_type is None:
        return None
    beats = _safe_positive_int(raw_beats)
    beat_type = _safe_positive_int(raw_type)
    if beats is None or beat_type is None:
        localized_warning(
            logger,
            "warning.invalidMeter",
            "分谱 %s 小节 %s 的拍号 beats=%s、beat-type=%s 无效，沿用前一个拍号",
            part=part_id,
            measure=measure_index,
            beats=raw_beats,
            beat_type=raw_type,
        )
        return None
    return (beats, beat_type)


def _measure_start_attributes(measure: ET.Element, ns: str) -> list[ET.Element]:
    """Return <attributes> elements declared before the first note in a measure."""
    result = []
    for child in measure:
        if child.tag == _q(ns, "note"):
            break
        if child.tag == _q(ns, "attributes"):
            result.append(child)
    return result


def _collect_measure_declarations(
    declarations: _PageDeclarations,
    measure: ET.Element,
    index: int,
    ns: str,
    default_divisions: int,
) -> int:
    tempo = _extract_measure_tempo(measure, ns)
    if tempo is not None:
        declarations.tempos.setdefault(index, tempo)
    for attrs in _measure_start_attributes(measure, ns):
        meter = _declared_meter(
            attrs, ns, part_id=declarations.part_id, measure_index=index
        )
        if meter is not None:
            declarations.meters.setdefault(index, meter)
        fifths = _text(attrs.find(f"{_q(ns, 'key')}/{_q(ns, 'fifths')}"))
        key = _fifths_to_key(fifths, part_id=declarations.part_id, measure_index=index)
        if key is not None:
            declarations.keys.setdefault(index, key)
        divisions = _safe_positive_int(_text(attrs.find(_q(ns, "divisions"))))
        if divisions is not None:
            declarations.divisions.setdefault(index, divisions)
            if default_divisions == 1:
                return divisions
    return default_divisions


def _page_declarations(
    parts: list[ET.Element], ns: str
) -> dict[str, _PageDeclarations]:
    """Per-part declarations at measure starts; tempo declarations stay shared."""
    result: dict[str, _PageDeclarations] = {}
    shared_tempos: dict[int, int] = {}
    default_divisions = 1
    for part_index, part in enumerate(parts, start=1):
        part_id = part.get("id") or str(part_index)
        declarations = result.setdefault(part_id, _PageDeclarations(part_id=part_id))
        declarations.tempos = shared_tempos
        for index, measure in enumerate(part.findall(_q(ns, "measure")), start=1):
            default_divisions = _collect_measure_declarations(
                declarations, measure, index, ns, default_divisions
            )
    for declarations in result.values():
        declarations.default_divisions = default_divisions
    return result


def _extract_title(root: ET.Element, ns: str) -> str | None:
    work_title = root.find(f"{_q(ns, 'work')}/{_q(ns, 'work-title')}")
    movement_title = root.find(_q(ns, "movement-title"))
    return _text(work_title) or _text(movement_title)


def _extract_instrument_profile(root: ET.Element, ns: str) -> InstrumentProfile:
    for field in root.findall(f".//{_q(ns, 'miscellaneous-field')}"):
        name = (field.get("name") or "").strip().lower()
        value = (_text(field) or "").strip().lower()
        if (
            name == "score-trans-instrument-profile"
            and value in SUPPORTED_INSTRUMENT_PROFILES
        ):
            return normalize_instrument_profile(value)
    part_name = _text(
        root.find(f"{_q(ns, 'part-list')}/{_q(ns, 'score-part')}/{_q(ns, 'part-name')}")
    )
    normalized = (part_name or "").strip().lower()
    if normalized in {"二胡", "erhu"}:
        return "erhu"
    if normalized in {"阮", "中阮", "ruan", "zhongruan", "zhong ruan"}:
        return "ruan"
    if normalized in {"古筝", "guzheng", "zheng"}:
        return "guzheng"
    return "general"


def _extract_measure_tempo(measure: ET.Element, ns: str) -> int | None:
    for sound in measure.findall(f".//{_q(ns, 'sound')}"):
        value = sound.get("tempo")
        if value:
            try:
                tempo = int(float(value))
            except ValueError:
                continue
            if 20 <= tempo <= 300:
                return tempo
    for metronome in measure.findall(f".//{_q(ns, 'metronome')}"):
        value = _text(metronome.find(_q(ns, "per-minute")))
        if value:
            try:
                tempo = int(float(value))
            except ValueError:
                continue
            if 20 <= tempo <= 300:
                return tempo
    return None


def _display_measure_number(measure: ET.Element, fallback: int) -> str | int:
    raw = measure.get("number")
    if raw is None or raw.strip() == "":
        return fallback
    try:
        return int(raw)
    except ValueError:
        return raw


def _read_measure_structure(
    xml_measure: ET.Element,
    ns: str,
    measure: Measure,
) -> None:
    print_element = xml_measure.find(_q(ns, "print"))
    if print_element is not None:
        measure.new_page = _is_yes(print_element.get("new-page"))
        measure.new_system = _is_yes(print_element.get("new-system"))

    for barline in xml_measure.findall(_q(ns, "barline")):
        bar_style = (barline.findtext(_q(ns, "bar-style")) or "").strip().lower()
        if bar_style == "light-light":
            measure.section_end = True
        repeat = barline.find(_q(ns, "repeat"))
        if repeat is not None:
            _read_repeat(repeat, measure)

        ending = barline.find(_q(ns, "ending"))
        if ending is None:
            continue
        _read_ending(ending, measure)


def _is_yes(value: str | None) -> bool:
    return (value or "").strip().lower() in {"yes", "true", "1"}


def _read_repeat(repeat: ET.Element, measure: Measure) -> None:
    direction = (repeat.get("direction") or "").strip().lower()
    if direction == "forward":
        measure.repeat_start = True
    elif direction == "backward":
        measure.repeat_end = True
        _repeat_times(repeat, measure)


def _read_ending(ending: ET.Element, measure: Measure) -> None:
    number = (ending.get("number") or "").strip()
    ending_type = (ending.get("type") or "").strip().lower()
    try:
        number = normalize_ending_number(number)
    except ValueError:
        # 无效编号（空值、非正整数等）：丢弃该房子标记，不阻断整体转换。
        return
    if ending_type == "start":
        measure.ending_start = number
    elif ending_type == "stop":
        measure.ending_stop = number
    elif ending_type == "discontinue":
        measure.ending_discontinue = number


def _repeat_times(repeat: ET.Element, measure: Measure) -> None:
    times = repeat.get("times")
    if times:
        try:
            parsed_times = int(times)
        except ValueError:
            pass
        else:
            if parsed_times > 0:
                measure.repeat_count = parsed_times
