"""Write chord markers as standard MusicXML harmony elements."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import Measure, TextBlock
from ...notation.harmony import textblock_to_chord


def measure_chord_blocks(measure: Measure) -> list[TextBlock]:
    return sorted(
        (
            block
            for block in measure.text_blocks
            if block.role == "chord" and block.bbox is None and block.text.strip()
        ),
        key=lambda block: (
            block.start if block.start is not None else Fraction(0),
            block.direction_lane,
        ),
    )


def _append_pitch_name(
    parent: ET.Element, step: str, alter: int, step_tag: str
) -> None:
    step_el = ET.SubElement(parent, step_tag)
    step_el.text = step
    if alter:
        alter_el = ET.SubElement(
            parent, "root-alter" if step_tag == "root-step" else "bass-alter"
        )
        alter_el.text = str(alter)


def append_harmony_xml(parent: ET.Element, block: TextBlock) -> None:
    spec = textblock_to_chord(block)
    attrs = {"placement": block.placement} if block.placement else {}
    harmony = ET.SubElement(parent, "harmony", attrs)
    root = ET.SubElement(harmony, "root")
    _append_pitch_name(root, spec.root_step, spec.root_alter, "root-step")

    kind = ET.SubElement(harmony, "kind")
    kind.text = spec.kind
    if spec.kind_text_explicit:
        kind.set("text", spec.kind_text)

    if spec.bass_step:
        bass = ET.SubElement(harmony, "bass")
        _append_pitch_name(bass, spec.bass_step, spec.bass_alter, "bass-step")

    for degree_spec in spec.degrees:
        degree = ET.SubElement(harmony, "degree")
        ET.SubElement(degree, "degree-value").text = degree_spec.value
        if degree_spec.alter:
            ET.SubElement(degree, "degree-alter").text = str(degree_spec.alter)
        ET.SubElement(degree, "degree-type").text = degree_spec.degree_type

    # 时间位置由 timeline 的 forward/backup 游标移到 block.start 保证，
    # 因此默认不写 offset，避免解析端 cursor + offset 重复推进。
    if block.staff:
        staff = ET.SubElement(harmony, "staff")
        staff.text = block.staff
