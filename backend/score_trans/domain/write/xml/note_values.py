"""MusicXML 的时值采用整数分度，音高变化量保持分数精度。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal, localcontext
from fractions import Fraction

from ....models.score import (
    Event,
    JianpuPitch,
)
from ...notation.constants import (
    TOKEN_TO_MUSICXML_ACCIDENTAL,
)
from ...notation.pitch_spelling import jianpu_pitch_to_written


def _append_pitch_xml(
    note: ET.Element, pitch_value: JianpuPitch, measure_key: str
) -> Fraction:
    step, alter, octave = jianpu_pitch_to_written(
        pitch_value.degree,
        pitch_value.accidental,
        pitch_value.octave,
        measure_key,
    )
    # 还原号(n/♮)语义：把调号里的升降取消，用自然音。jianpu_pitch_to_written 会把
    # accidental=0 当成"无升降"而叠加调号(key_alter)，导致还原号被错误映射回升/降音。
    # 这里显式将还原号的 alter 归 0，确保写出自然音(不写 <alter>，且 _musicxml_accidental_name
    # 会据此输出 <accidental>natural</accidental>)。
    if pitch_value.accidental_text in {"♮", "n"}:
        alter = Fraction(0)
    pitch = ET.SubElement(note, "pitch")
    ET.SubElement(pitch, "step").text = step
    if alter:
        ET.SubElement(pitch, "alter").text = _fraction_to_decimal_text(alter)
    ET.SubElement(pitch, "octave").text = str(octave)
    return alter


def _musicxml_accidental_name(
    accidental_text: str,
    written_alter: Fraction,
) -> str | None:
    token = {
        Fraction(-2, 1): "bb",
        Fraction(-3, 2): "tqf",
        Fraction(-1, 1): "b",
        Fraction(-1, 2): "qf",
        Fraction(0, 1): "n",
        Fraction(1, 2): "qs",
        Fraction(1, 1): "#",
        Fraction(3, 2): "tqs",
        Fraction(2, 1): "x",
    }.get(written_alter)
    if token is None:
        return None
    if accidental_text in {"♮", "n"} and written_alter == 0:
        token = "n"
    return TOKEN_TO_MUSICXML_ACCIDENTAL.get(token)


def _fraction_to_decimal_text(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    with localcontext() as context:
        context.prec = max(
            28,
            len(str(abs(value.numerator))) + len(str(value.denominator)) + 4,
        )
        decimal_value = Decimal(value.numerator) / Decimal(value.denominator)
    return format(decimal_value, "f").rstrip("0").rstrip(".")


def _fraction_to_type(duration: Fraction) -> tuple[str, int]:
    base = {
        Fraction(4, 1): "whole",
        Fraction(2, 1): "half",
        Fraction(1, 1): "quarter",
        Fraction(1, 2): "eighth",
        Fraction(1, 4): "16th",
        Fraction(1, 8): "32nd",
    }
    if duration in base:
        return base[duration], 0
    for value, name in base.items():
        for dot_count in range(1, 4):
            multiplier = Fraction((1 << (dot_count + 1)) - 1, 1 << dot_count)
            if duration == value * multiplier:
                return name, dot_count
    return "quarter", 0


def _notated_duration(event: Event) -> Fraction:
    if not event.tuplet_count:
        return event.duration
    normal_notes = event.tuplet_normal_count or _tuplet_normal_notes(event.tuplet_count)
    return event.duration * Fraction(event.tuplet_count, normal_notes)


def _tuplet_normal_notes(actual_notes: int) -> int:
    normal_notes = 1
    while normal_notes * 2 <= actual_notes:
        normal_notes *= 2
    return max(1, normal_notes)
