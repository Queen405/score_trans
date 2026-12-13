"""按逻辑分谱组装 Audiveris 的各段 MusicXML，保留原始音符和来源标识。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from ..models.common.errors import ExternalToolError
from ..models.common.messages import LocalizedMessage, msg
from .omr_instruments import add_definition, map_instruments
from .omr_measures import measure_grid, restore_divisions, silent_bar
from .omr_staff_pair import visible_bars
from .omr_systems import ParallelSystem
from .part_alignment import PartIdentity, TrackKey, track_keys
from .xml_utils import _local_name, _namespace, _q


@dataclass(slots=True)
class _Part:
    body: ET.Element
    definition: ET.Element
    measures: list[ET.Element]
    identity: PartIdentity
    staves: int


def _part(
    part: ET.Element, definitions: dict[str, ET.Element], pid: str, ns: str
) -> _Part:
    definition = definitions.get(pid)
    if definition is None:
        definition = ET.Element(_q(ns, "score-part"), {"id": pid})
        ET.SubElement(definition, _q(ns, "part-name")).text = pid
    name = definition.findtext(_q(ns, "part-name")) or pid
    staves = part.findtext(f".//{_q(ns, 'staves')}") or "1"
    if not staves.isdigit() or not 1 <= int(staves) <= 32:
        raise ExternalToolError("Audiveris 输出的谱表数无效。")
    clef = part.findtext(f".//{_q(ns, 'clef')}/{_q(ns, 'sign')}") or ""
    identity = PartIdentity(name, staves, pid, clef)
    part.set("id", pid)
    return _Part(
        part, definition, part.findall(_q(ns, "measure")), identity, int(staves)
    )


def _parts(root: ET.Element, ns: str) -> list[_Part]:
    definitions = {
        p.attrib["id"]: p
        for p in root.findall(f"{_q(ns, 'part-list')}/{_q(ns, 'score-part')}")
        if p.get("id")
    }
    result = [
        _part(part, definitions, part.get("id") or f"P{i}", ns)
        for i, part in enumerate(root.findall(_q(ns, "part")), 1)
    ]
    if not any(p.measures for p in result):
        raise ExternalToolError("Audiveris 乐章中没有可读取的小节。")
    if len({p.identity.xml_id for p in result}) != len(result):
        raise ExternalToolError("Audiveris 乐章内的分谱 ID 重复。")
    return result


def _placeholder(part: _Part, count: int, ns: str) -> bool:
    """仅允许覆盖 Audiveris 明确隐藏的空谱表，保留带原谱锚点的真实休止。"""
    return visible_bars(part.measures[:count], ns) == [False] * count


def _place_above(
    upper: dict[TrackKey, _Part], lower: dict[TrackKey, _Part], count: int, ns: str
) -> bool:
    if not upper.keys() < lower.keys() or any(
        len(p.measures) != count for p in upper.values()
    ):
        return False
    if not all(_placeholder(lower[k], count, ns) for k in upper):
        return False
    path = f"{_q(ns, 'attributes')}/{_q(ns, 'divisions')}"
    for key, source in upper.items():
        target = lower[key]
        units = [m.findtext(path) for m in target.measures[:count] if m.findtext(path)]
        if units and len(target.measures) > count:
            restore_divisions(target.measures[count], ns, units[-1])
        map_instruments(source.body, source.definition, target.definition, ns)
        target.measures[:count] = source.measures
        target.body[:] = target.measures
    return True


def _read_groups(
    roots: list[ET.Element], ns: str, warnings: list[LocalizedMessage]
) -> list[list[_Part]]:
    groups = []
    for index, root in enumerate(roots, 1):
        parts = _parts(root, ns)
        if len({len(p.measures) for p in parts}) > 1:
            warnings.append(msg("warning.movementMeasures", index=index))
        groups.append(parts)
    return groups


def _segments(
    roots: list[ET.Element],
    ns: str,
    parallel: dict[int, ParallelSystem],
    warnings: list[LocalizedMessage],
) -> list[dict[TrackKey, _Part]]:
    groups = _read_groups(roots, ns, warnings)
    keys = track_keys([[p.identity for p in parts] for parts in groups])
    rows = []
    for i, (ids, parts) in enumerate(zip(keys, groups, strict=True)):
        current = dict(zip(ids, parts, strict=True))
        if (
            i in parallel
            and rows
            and _place_above(rows[-1], current, parallel[i].count, ns)
        ):
            rows.pop()
            warnings.append(msg("warning.movementAligned", count=parallel[i].count))
        elif rows and current.keys() != rows[-1].keys():
            warnings.append(
                msg(
                    "warning.movementParts",
                    index=i + 1,
                    before=len(rows[-1]),
                    after=len(current),
                )
            )
        rows.append(current)
    return rows


def _catalog_tracks(
    catalog: ET.Element, rows: list[dict[TrackKey, _Part]], ns: str
) -> dict[TrackKey, _Part]:
    tracks = {}
    for row in rows:
        for key, part in row.items():
            if key in tracks:
                map_instruments(part.body, part.definition, tracks[key].definition, ns)
                continue
            if part.definition not in catalog:
                add_definition(catalog, part.definition, part.body, ns)
            tracks[key] = part
    return tracks


def _assemble(root: ET.Element, rows: list[dict[TrackKey, _Part]], ns: str) -> None:
    catalog = root.find(_q(ns, "part-list"))
    if catalog is None:
        catalog = ET.Element(_q(ns, "part-list"))
        root.insert(list(root).index(root.find(_q(ns, "part"))), catalog)
    for part in root.findall(_q(ns, "part")):
        root.remove(part)
    tracks = _catalog_tracks(catalog, rows, ns)
    grid = measure_grid([[p.body for p in row.values()] for row in rows], ns)
    for key, target in tracks.items():
        body = ET.Element(_q(ns, "part"), target.body.attrib)
        for row, bars in zip(rows, grid, strict=True):
            measures = row[key].body.findall(_q(ns, "measure")) if key in row else []
            body.extend(measures)
            body.extend(
                silent_bar(bar, ns, target.staves) for bar in bars[len(measures) :]
            )
        root.append(body)


def _retag(root: ET.Element, source: str, ns: str) -> None:
    for node in root.iter():
        if _namespace(node.tag) == source:
            node.tag = _q(ns, _local_name(node.tag))


def merge_movements(
    roots: list[ET.Element], parallel: dict[int, ParallelSystem]
) -> tuple[ET.Element, list[LocalizedMessage]]:
    """输入是刚解码的独立文档。只重排内存中的元素，保留引擎导出的原文件。"""
    ns = _namespace(roots[0].tag)
    for root in roots[1:]:
        source = _namespace(root.tag)
        if source != ns:
            _retag(root, source, ns)
    warnings: list[LocalizedMessage] = []
    rows = _segments(roots, ns, parallel, warnings)
    first = next(iter(rows[0].values())).body
    root = next(r for r in roots if first in r)
    _assemble(root, rows, ns)
    if len(rows) == 1 and len(roots) == 2 and parallel[1].pair:
        parallel[1].pair.record(root, ns)
    return root, warnings
