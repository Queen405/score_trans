"""按拍点写入速度、力度和文本，反复边界随所属小节输出。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Event,
    JianpuScore,
    Measure,
    TextBlock,
)
from ...notation.constants import (
    DYNAMICS,
    METRONOME_SYMBOL_TO_MUSICXML_UNIT,
    MUSICXML_METRONOME_UNIT_TO_SYMBOL,
)


def _has_matching_direction(
    event: Event,
    event_start: Fraction,
    blocks: list[TextBlock],
) -> bool:
    return bool(
        event.dynamic
        and any(
            block.direction_kind == "dynamics"
            and block.text == event.dynamic
            and _block_start(block) == event_start
            for block in blocks
        )
    )


def _measure_direction_blocks(
    score: JianpuScore,
    measure: Measure,
    *,
    measure_index: int,
    tempo: int | None,
    allow_tempo: bool,
) -> list[TextBlock]:
    blocks = _labels(measure, allow_tempo)
    if measure_index == 1:
        blocks = [
            *(
                block
                for block in score.text_blocks
                if block.role != "title" and block.text.strip()
            ),
            *blocks,
        ]
    if tempo is not None and not any(
        block.direction_kind == "metronome" for block in blocks
    ):
        blocks.insert(
            0,
            TextBlock(
                text=f"♩={tempo}",
                role="expression",
                start=Fraction(0, 1),
                placement="above",
                direction_kind="metronome",
            ),
        )
    return sorted(blocks, key=_block_start)


def _block_start(block: TextBlock) -> Fraction:
    return block.start if block.start is not None else Fraction(0, 1)


def _append_direction_xml(parent: ET.Element, block: TextBlock) -> None:
    attributes = {"placement": block.placement} if block.placement else {}
    direction = ET.SubElement(parent, "direction", attributes)
    direction_type = ET.SubElement(direction, "direction-type")
    sound_tempo = _direction_value(direction_type, block)
    if block.direction_voice:
        ET.SubElement(direction, "voice").text = block.direction_voice
    if block.staff:
        ET.SubElement(direction, "staff").text = block.staff
    if sound_tempo is not None:
        ET.SubElement(direction, "sound", {"tempo": sound_tempo})


def _append_print_xml(parent: ET.Element, measure: Measure) -> None:
    attributes: dict[str, str] = {}
    if getattr(measure, "new_page", False):
        attributes["new-page"] = "yes"
    if getattr(measure, "new_system", False):
        attributes["new-system"] = "yes"
    if attributes:
        ET.SubElement(parent, "print", attributes)


def _append_barline_xml(parent: ET.Element, measure: Measure) -> None:
    _left_barline(parent, measure)

    ending_stop = getattr(measure, "ending_stop", None)
    ending_discontinue = getattr(measure, "ending_discontinue", None)
    if (
        measure.repeat_end
        or ending_stop is not None
        or ending_discontinue is not None
        or measure.section_end
    ):
        barline = ET.SubElement(parent, "barline", {"location": "right"})
        if measure.section_end:
            ET.SubElement(barline, "bar-style").text = "light-light"
        if ending_stop is not None:
            ET.SubElement(
                barline,
                "ending",
                {"number": ending_stop, "type": "stop"},
            )
        if ending_discontinue is not None:
            ET.SubElement(
                barline,
                "ending",
                {"number": ending_discontinue, "type": "discontinue"},
            )
        if measure.repeat_end:
            repeat_attributes = {"direction": "backward"}
            if measure.repeat_count > 1:
                repeat_attributes["times"] = str(measure.repeat_count)
            ET.SubElement(barline, "repeat", repeat_attributes)


def _labels(measure: Measure, allow_tempo: bool) -> list[TextBlock]:
    blocks = [
        block
        for block in measure.text_blocks
        if block.role not in {"measure_number", "lyric", "title", "chord"}
        and block.text.strip()
        and (allow_tempo or block.direction_kind != "metronome")
    ]
    return blocks


def _metronome(direction_type: ET.Element, block: TextBlock) -> str | None:
    sound_tempo = None
    match = re.fullmatch(
        r"(.+?)(\.*)=(\d+(?:\.\d+)?)",
        block.text.strip(),
    )
    unit_token = match.group(1) if match else ""
    beat_unit = METRONOME_SYMBOL_TO_MUSICXML_UNIT.get(
        unit_token,
        unit_token if unit_token in MUSICXML_METRONOME_UNIT_TO_SYMBOL else None,
    )
    if match and beat_unit is not None:
        metronome = ET.SubElement(direction_type, "metronome")
        ET.SubElement(metronome, "beat-unit").text = beat_unit
        for _dot in match.group(2):
            ET.SubElement(metronome, "beat-unit-dot")
        ET.SubElement(metronome, "per-minute").text = match.group(3)
        sound_tempo = match.group(3)
    else:
        ET.SubElement(direction_type, "words").text = block.text
    return sound_tempo


def _left_barline(parent: ET.Element, measure: Measure) -> None:
    ending_start = getattr(measure, "ending_start", None)
    if measure.repeat_start or ending_start is not None:
        barline = ET.SubElement(parent, "barline", {"location": "left"})
        if ending_start is not None:
            ET.SubElement(
                barline,
                "ending",
                {"number": ending_start, "type": "start"},
            )
        if measure.repeat_start:
            ET.SubElement(barline, "repeat", {"direction": "forward"})


def _direction_value(direction_type: ET.Element, block: TextBlock) -> str | None:
    kind = block.direction_kind or "words"
    sound_tempo: str | None = None
    if kind == "dynamics" and block.text in DYNAMICS:
        dynamics = ET.SubElement(direction_type, "dynamics")
        ET.SubElement(dynamics, block.text)
    elif kind == "rehearsal":
        ET.SubElement(direction_type, "rehearsal").text = block.text
    elif kind == "metronome":
        sound_tempo = _metronome(direction_type, block)
    elif kind in {"wedge", "pedal", "octave-shift"} and block.direction_attributes.get(
        "type"
    ):
        ET.SubElement(direction_type, kind, dict(block.direction_attributes))
    else:
        ET.SubElement(direction_type, "words").text = block.text
    return sound_tempo
