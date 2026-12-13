from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator


def _namespace(tag: str) -> str:
    if tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}" if ns else tag


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if tag.startswith("{") else tag


def _text(element: ET.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    return element.text.strip()


def measure_children(measure: ET.Element, ns: str) -> Iterator[ET.Element]:
    """同一小节内重复导出的音符只读一次，边界配对与时值游标共用这一顺序。"""
    seen: set[str] = set()
    for child in measure:
        if child.tag == _q(ns, "note"):
            note_id = (child.get("id") or "").strip()
            if note_id and note_id in seen:
                continue
            if note_id:
                seen.add(note_id)
        yield child
