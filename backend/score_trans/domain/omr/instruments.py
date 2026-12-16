"""跨乐章合并乐器表。乐器引用属于分谱，原谱符号 ID 独立保留。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from copy import deepcopy

from ..xml_utils import _local_name, _q

_MIDI_TAGS = {"midi-device", "midi-instrument"}


def _allocate(preferred: str, prefix: str, used: set[str]) -> str:
    candidate = preferred
    counter = 1
    while candidate in used:
        candidate = f"{prefix}{counter}"
        counter += 1
    used.add(candidate)
    return candidate


def _relink(body: ET.Element, mapping: dict[str, str]) -> None:
    for node in body.iter():
        if _local_name(node.tag) in {"instrument", "instrument-change", *_MIDI_TAGS}:
            if target := mapping.get(node.get("id", "")):
                node.set("id", target)


def add_definition(
    catalog: ET.Element, definition: ET.Element, body: ET.Element, ns: str
) -> None:
    used = {el.attrib["id"] for el in catalog.iter() if "id" in el.attrib}
    pid = _allocate(definition.attrib["id"], "P", used)
    definition.set("id", pid)
    body.set("id", pid)
    mapping = {}
    for instrument in definition.findall(_q(ns, "score-instrument")):
        original = instrument.attrib["id"]
        mapping[original] = _allocate(original, f"{pid}-I", used)
        instrument.set("id", mapping[original])
    _relink(definition, mapping)
    _relink(body, mapping)
    catalog.append(definition)


def _signature(
    instrument: ET.Element, definition: ET.Element, ns: str
) -> tuple[str, ...]:
    fields = ["instrument-name", "instrument-sound"]
    midi = next(
        (
            child
            for child in definition.findall(_q(ns, "midi-instrument"))
            if child.get("id") == instrument.get("id")
        ),
        None,
    )
    patch = tuple(
        (midi.findtext(_q(ns, field)) or "") if midi is not None else ""
        for field in ("midi-bank", "midi-program", "midi-unpitched")
    )
    return (*(instrument.findtext(_q(ns, key)) or "" for key in fields), *patch)


def _copy_instrument(
    source: ET.Element, instrument: ET.Element, target: ET.Element, new_id: str
) -> None:
    # MusicXML 要求 score-instrument 位于所有 MIDI 配置之前。
    position = next(
        (
            i
            for i, node in enumerate(target)
            if _local_name(node.tag) in _MIDI_TAGS | {"player"}
        ),
        len(target),
    )
    copy = deepcopy(instrument)
    copy.set("id", new_id)
    target.insert(position, copy)
    for child in source:
        if _local_name(child.tag) in _MIDI_TAGS and child.get("id") == instrument.get(
            "id"
        ):
            extra = deepcopy(child)
            extra.set("id", new_id)
            target.append(extra)


def map_instruments(
    body: ET.Element, source: ET.Element, target: ET.Element, ns: str
) -> None:
    """按名称、音色和 MIDI 配置逐个匹配。不能假定两个乐章的乐器声明顺序相同。"""
    existing = target.findall(_q(ns, "score-instrument"))
    used = {n.attrib["id"] for n in existing}
    mapping = {}
    for instrument in source.findall(_q(ns, "score-instrument")):
        original = instrument.attrib["id"]
        signature = _signature(instrument, source, ns)
        match = next(
            (n for n in existing if _signature(n, target, ns) == signature), None
        )
        if match is not None:
            mapping[original] = match.attrib["id"]
            existing.remove(match)
        else:
            prefix = target.attrib["id"] + "-I"
            new_id = _allocate(prefix + "1", prefix, used)
            _copy_instrument(source, instrument, target, new_id)
            mapping[original] = new_id
    _relink(body, mapping)
