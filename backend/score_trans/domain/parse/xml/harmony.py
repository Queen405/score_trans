"""Parse MusicXML harmony elements into positioned chord text blocks."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import logging
import xml.etree.ElementTree as ET

from ....models.score import TextBlock
from ....utils.warnings import localized_warning
from ...notation.harmony import ChordSpec, chord_to_textblock, kind_suffix
from ...xml_utils import _q, _text

logger = logging.getLogger(__name__)

_ALTER_MARKS = {2: "##", 1: "#", 0: "", -1: "b", -2: "bb"}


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
    return max(Fraction(0), Fraction(start) + offset / max(1, divisions))


def _degree_tokens(degree: ET.Element) -> tuple[str, str] | None:
    val_el = _child(degree, "degree-value")
    val = (
        (val_el.get("text") or _text(val_el) or "").strip()
        if val_el is not None
        else ""
    )
    if not val:
        return None
    alter = _alter_int(_child(degree, "degree-alter"))
    mark = _ALTER_MARKS.get(alter, "#" * alter if alter > 0 else "b" * (-alter))
    type_el = _child(degree, "degree-type")
    dtype = (_text(type_el) or "add").strip() if type_el is not None else "add"
    if dtype == "add":
        tok = f"add{mark}{val}"
        return tok, tok
    if dtype == "subtract":
        tok = f"omit{mark}{val}"
        return tok, f"no{mark}{val}"
    tok = f"{mark}{val}" if dtype == "alter" else f"{dtype}{mark}{val}"
    return tok, tok


def _merge_degrees(suffix: str, degrees: list[ET.Element]) -> str:
    combined = suffix
    added: list[str] = []
    for d in degrees:
        pair = _degree_tokens(d)
        if pair is None:
            continue
        tok, alt_tok = pair
        if tok in combined or alt_tok in combined:
            continue
        added.append(tok)
        combined += tok
    if not added:
        return suffix
    extra = added[0] if len(added) == 1 else "(" + ",".join(added) + ")"
    return suffix + extra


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


def _block_from_group(
    group: list[ET.Element],
    ns: str,
    position: Fraction,
    measure_number: str | int | None,
    staff: str | None,
    voice: str | None,
) -> TextBlock | None:
    root_el = group[0]
    root_step, root_alter = _step_alter(root_el, "root-step", "root-alter", ns)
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
    kind = (_text(kind_el) or "major") if kind_el is not None else "major"
    has_text = kind_el is not None and "text" in kind_el.attrib
    kind_text = kind_el.get("text", "").strip() if has_text else ""
    bass_el = _child(group, "bass")
    bass_step, bass_alter = _step_alter(bass_el, "bass-step", "bass-alter", ns)
    spec = ChordSpec(
        root_step=root_step,
        root_alter=root_alter,
        kind=kind,
        kind_text=kind_text,
        kind_text_explicit=has_text,
        bass_step=bass_step,
        bass_alter=bass_alter,
    )
    degrees = [e for e in group if _local(e.tag) == "degree"]
    merged_suffix = _merge_degrees(kind_suffix(spec), degrees)
    if merged_suffix != kind_suffix(spec):
        spec = replace(
            spec, kind="other", kind_text=merged_suffix, kind_text_explicit=True
        )
    block = chord_to_textblock(
        spec,
        position,
        lane=1,
        measure_number=measure_number,
        staff=staff,
    )
    block.direction_voice = voice
    return block


def parse_musicxml_harmonies(
    harmony: ET.Element,
    ns: str,
    start: Fraction,
    measure_number: str | int | None,
    divisions: int,
) -> list[TextBlock]:
    """解析一个 <harmony>（含 arrangement="vertical" 多 <root> 叠置组）为和弦块列表。"""
    if harmony.get("print-object") == "no":
        return []
    position = _position(harmony, ns, start, divisions)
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
        block = _block_from_group(group, ns, position, measure_number, staff, voice)
        if block is not None:
            out.append(block)
    return out
