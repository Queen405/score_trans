"""按谱面声明读取调拍、速度、反复和小节编号。"""

from __future__ import annotations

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
from ...notation.constants import (
    FIFTHS_TO_KEY,
)
from ...notation.endings import normalize_ending_number
from ...xml_utils import (
    _q,
    _text,
)


@dataclass(slots=True)
class _PageDeclarations:
    meters: dict[int, tuple[int, int]] = dataclass_field(default_factory=dict)
    tempos: dict[int, int] = dataclass_field(default_factory=dict)
    keys: dict[int, str] = dataclass_field(default_factory=dict)
    divisions: dict[int, int] = dataclass_field(default_factory=dict)


def _declared_meter(attrs: ET.Element, ns: str) -> tuple[int, int] | None:
    beats = _text(attrs.find(f"{_q(ns, 'time')}/{_q(ns, 'beats')}"))
    beat_type = _text(attrs.find(f"{_q(ns, 'time')}/{_q(ns, 'beat-type')}"))
    return (int(beats), int(beat_type)) if beats and beat_type else None


def _page_declarations(parts: list[ET.Element], ns: str) -> _PageDeclarations:
    """Apply shared declarations at their bar, before parsing any part."""
    result = _PageDeclarations()
    for part in parts:
        for index, measure in enumerate(part.findall(_q(ns, "measure")), start=1):
            tempo = _extract_measure_tempo(measure, ns)
            if tempo is not None:
                result.tempos.setdefault(index, tempo)
            attrs = measure.find(_q(ns, "attributes"))
            if attrs is None:
                continue
            meter = _declared_meter(attrs, ns)
            if meter is not None:
                result.meters.setdefault(index, meter)
            fifths = _text(attrs.find(f"{_q(ns, 'key')}/{_q(ns, 'fifths')}"))
            if fifths is not None:
                result.keys.setdefault(index, FIFTHS_TO_KEY.get(int(fifths), "C"))
            divisions = _text(attrs.find(_q(ns, "divisions")))
            if divisions:
                result.divisions.setdefault(index, int(divisions))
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
