"""Parse MusicXML harmony elements into positioned chord text blocks."""

from __future__ import annotations

from fractions import Fraction
import logging
import xml.etree.ElementTree as ET

from ....models.score import Measure, TextBlock
from ....utils.warnings import localized_warning
from ...notation.harmony import ChordSpec, chord_to_textblock
from ...notation.harmony_degrees import ChordDegree
from ...xml_utils import _q, _text

logger = logging.getLogger(__name__)

_KIND_ALIASES = {"minor-major-seventh": "major-minor"}


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _child(parent: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in parent if _local(c.tag) == name), None)


def _step_alter(
    parent: ET.Element | None, step_tag: str, alter_tag: str, ns: str
) -> tuple[str, int]:
    if parent is None:
        return "", 0
    step = (_text(parent.find(_q(ns, step_tag))) or "").strip().upper()
    raw = _text(parent.find(_q(ns, alter_tag)))
    try:
        alter = int(Fraction(raw)) if raw else 0
    except (ValueError, ZeroDivisionError):
        alter = 0
    return (step if step in ("A", "B", "C", "D", "E", "F", "G") else ""), alter


def _alter_int(el: ET.Element | None) -> int:
    if el is None:
        return 0
    raw = _text(el)
    try:
        return int(Fraction(raw)) if raw else 0
    except (ValueError, ZeroDivisionError):
        return 0


def _position(
    harmony: ET.Element, ns: str, start: Fraction, divisions: int
) -> Fraction:
    offset_raw = _text(harmony.find(_q(ns, "offset"))) or "0"
    try:
        offset = Fraction(offset_raw)
    except (ValueError, ZeroDivisionError):
        offset = Fraction(0)
    return Fraction(start) + offset / max(1, divisions)


def _read_degree(degree: ET.Element) -> ChordDegree | None:
    val_el = _child(degree, "degree-value")
    val = (
        (val_el.get("text") or _text(val_el) or "").strip()
        if val_el is not None
        else ""
    )
    if not val:
        return None
    type_el = _child(degree, "degree-type")
    degree_type = (_text(type_el) or "add").strip() if type_el is not None else "add"
    return ChordDegree(val, _alter_int(_child(degree, "degree-alter")), degree_type)


def _merge_degrees(elements: list[ET.Element]) -> list[ChordDegree]:
    """按完整语义精确去重，保留原始顺序及 add1/add11 等前缀相近项。"""
    result: list[ChordDegree] = []
    seen: set[ChordDegree] = set()
    for element in elements:
        degree = _read_degree(element)
        if degree is None or degree in seen:
            continue
        seen.add(degree)
        result.append(degree)
    return result


def _harmony_groups(harmony: ET.Element) -> list[list[ET.Element]]:
    """按 XSD 子元素顺序分组：每个 <root> 开启一组，附随后的 kind/bass/degree。"""
    groups: list[list[ET.Element]] = []
    for child in harmony:
        tag = _local(child.tag)
        if tag == "root":
            groups.append([child])
        elif groups and tag in ("kind", "bass", "degree"):
            groups[-1].append(child)
    return groups


def _spec_from_group(group: list[ET.Element], ns: str) -> ChordSpec | None:
    root_step, root_alter = _step_alter(group[0], "root-step", "root-alter", ns)
    if not root_step:
        label = _text(_child(group, "kind")) or "harmony"
        localized_warning(
            logger,
            "warning.harmonyUnsupported",
            "忽略不支持的无根音和弦标记：%s",
            value=label,
        )
        return None
    kind_el = _child(group, "kind")
    raw_kind = (_text(kind_el) or "major") if kind_el is not None else "major"
    has_text = kind_el is not None and "text" in kind_el.attrib
    bass_step, bass_alter = _step_alter(
        _child(group, "bass"), "bass-step", "bass-alter", ns
    )
    return ChordSpec(
        root_step=root_step,
        root_alter=root_alter,
        kind=_KIND_ALIASES.get(raw_kind, raw_kind),
        kind_text=kind_el.get("text", "").strip() if has_text else "",
        kind_text_explicit=has_text,
        bass_step=bass_step,
        bass_alter=bass_alter,
        degrees=_merge_degrees([e for e in group if _local(e.tag) == "degree"]),
    )


def _block_from_group(
    group: list[ET.Element],
    ns: str,
    position: Fraction,
    measure_number: str | int | None,
    staff: str | None,
) -> TextBlock | None:
    spec = _spec_from_group(group, ns)
    if spec is None:
        return None
    return chord_to_textblock(
        spec, position, lane=1, measure_number=measure_number, staff=staff
    )


def _valid_position(
    harmony: ET.Element,
    ns: str,
    start: Fraction,
    measure: Measure,
    divisions: int,
) -> Fraction | None:
    position = _position(harmony, ns, start, divisions)
    if Fraction(0) <= position < measure.duration:
        return position
    localized_warning(
        logger,
        "warning.harmonyOffset",
        "第 %s 小节和弦起点 %s 超出小节时长 %s，已忽略该和弦",
        measure=measure.display_number,
        position=str(position),
        duration=str(measure.duration),
    )
    return None


def parse_musicxml_harmonies(
    harmony: ET.Element,
    ns: str,
    start: Fraction,
    measure: Measure,
    divisions: int,
) -> list[TextBlock]:
    """解析一个 <harmony>（含 arrangement="vertical" 多 <root> 叠置组）为和弦块列表。"""
    if harmony.get("print-object") == "no":
        return []
    position = _valid_position(harmony, ns, start, measure, divisions)
    if position is None:
        return []
    staff = _text(harmony.find(_q(ns, "staff")))
    voice = _text(harmony.find(_q(ns, "voice")))
    groups = _harmony_groups(harmony)
    if not groups:
        kind_el = harmony.find(_q(ns, "kind"))
        label = (
            _text(kind_el)
            or _text(harmony.find(_q(ns, "function")))
            or _text(harmony.find(_q(ns, "numeral")))
            or "harmony"
        )
        localized_warning(
            logger,
            "warning.harmonyUnsupported",
            "忽略不支持的无根音和弦标记：%s",
            value=label,
        )
        return []
    out: list[TextBlock] = []
    for group in groups:
        block = _block_from_group(group, ns, position, measure.display_number, staff)
        if block is not None:
            block.direction_voice = voice
            out.append(block)
    return out
