"""Parse MusicXML harmony elements into positioned chord text blocks."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import TextBlock
from ....utils.warnings import localized_warning
from ...notation.harmony import ChordSpec, chord_to_textblock
from ...xml_utils import _q, _text

logger = logging.getLogger(__name__)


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


def parse_musicxml_harmony(
    harmony: ET.Element,
    ns: str,
    start: Fraction,
    measure_number: str | int | None,
    divisions: int,
) -> TextBlock | None:
    if harmony.get("print-object") == "no":
        return None
    root = harmony.find(_q(ns, "root"))
    root_step, root_alter = _step_alter(root, "root-step", "root-alter", ns)
    if not root_step:
        kind_el = harmony.find(_q(ns, "kind"))
        label = _text(kind_el) or _text(harmony.find(_q(ns, "function"))) or "harmony"
        localized_warning(
            logger,
            "warning.harmonyUnsupported",
            "忽略不支持的无根音和弦标记：%s",
            value=label,
        )
        return None
    offset_raw = _text(harmony.find(_q(ns, "offset"))) or "0"
    try:
        offset = Fraction(offset_raw)
    except (ValueError, ZeroDivisionError):
        offset = Fraction(0)
    position = max(Fraction(0), Fraction(start) + offset / max(1, divisions))
    kind_el = harmony.find(_q(ns, "kind"))
    kind = (_text(kind_el) or "other") if kind_el is not None else "major"
    has_text = kind_el is not None and "text" in kind_el.attrib
    kind_text = (
        kind_el.get("text", "").strip() if (kind_el is not None and has_text) else ""
    )
    bass_step, bass_alter = _step_alter(
        harmony.find(_q(ns, "bass")), "bass-step", "bass-alter", ns
    )
    spec = ChordSpec(
        root_step=root_step,
        root_alter=root_alter,
        kind=kind,
        kind_text=kind_text,
        kind_text_explicit=has_text,
        bass_step=bass_step,
        bass_alter=bass_alter,
    )
    block = chord_to_textblock(
        spec,
        position,
        measure_number=measure_number,
        staff=_text(harmony.find(_q(ns, "staff"))),
    )
    block.direction_voice = _text(harmony.find(_q(ns, "voice")))
    return block
