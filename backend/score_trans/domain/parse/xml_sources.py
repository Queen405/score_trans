"""从记谱元素提取来源 ID，合并和弦成员时保留每种记号的来源。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ...models.score import (
    Event,
)
from .xml_tuplets import _PROVENANCE_PART_RE


def _note_provenance(note: ET.Element) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    xml_id = note.get("id") or ""
    for match in _PROVENANCE_PART_RE.finditer(xml_id):
        role = _source_role(match.group("role"))
        source_id = f"s{match.group('sheet')}:{match.group('token')}"
        result.setdefault(role, []).append(source_id)
    return result


def _source_role(code: str) -> str:
    return {
        "n": "note",
        "a": "accidental",
        "ad": "augmentation_dot",
        "ss": "slur_start",
        "se": "slur_stop",
        "ts": "tie_start",
        "te": "tie_stop",
        "ar": "articulation",
        "or": "ornament",
        "dy": "dynamic",
        "bo": "technical",
        "fi": "technical",
        "pl": "technical",
        "ap": "technical",
        "pa": "articulation",
        "fe": "articulation",
        "tu": "tuplet",
    }.get(code, code)


def _first_source(provenance: dict[str, list[str]], role: str) -> str | None:
    sources = provenance.get(role, [])
    return sources[0] if sources else None


def _merge_event_provenance(event: Event, provenance: dict[str, list[str]]) -> None:
    for role, sources in provenance.items():
        target = event.source_roles.setdefault(role, [])
        for source_id in sources:
            if source_id not in target:
                target.append(source_id)
            if source_id not in event.source_ids:
                event.source_ids.append(source_id)
