from __future__ import annotations

from collections.abc import Iterator
from itertools import combinations
from typing import TypedDict

from .scene import BBox, GeometryRecord, PublicationScene, SceneNode
from .style import PublicationStyle


class GeometryIssue(TypedDict):
    kind: str
    classes: tuple[str, ...]
    bbox: tuple[float, float, float, float]
    owner: str | None


_SPANNER_KINDS = frozenset({"tie", "slur", "slide"})
_GEOMETRY_EPSILON = 1e-3


_Ink = tuple[GeometryRecord, tuple[BBox, ...]]


def check_scene_geometry(
    scene: PublicationScene, style: PublicationStyle
) -> list[GeometryIssue]:
    """按遍历顺序报告越界，然后分别检查事件和独立图元的实际墨迹。"""
    width = scene.width / scene.coordinate_scale
    height = scene.height / scene.coordinate_scale
    issues: list[GeometryIssue] = []
    records: list[GeometryRecord] = []
    anchors: list[_Ink] = []
    primitives: list[_Ink] = []
    for node, owner in _walk_nodes(scene.nodes):
        record = _geometry_record(node, owner)
        if record is None:
            continue
        records.append(record)
        issues.extend(_overflow(node, record, width, height))
        ink = (record, node.ink_boxes or (record.bbox,))
        if "source-anchor" in record.classes:
            anchors.append(ink)
        elif record.kind not in _SPANNER_KINDS:
            primitives.append(ink)

    # 事件框含数字与歌词之间的留白。不要拿整框与共享的节奏线比较。
    issues.extend(_collisions(anchors, events=True))
    issues.extend(_collisions(primitives, events=False))
    scene.geometry_records = records
    scene.geometry_issues = issues
    return issues


def _walk_nodes(
    nodes: list[SceneNode],
    parent_owner: str | None = None,
) -> Iterator[tuple[SceneNode, str]]:
    for node in nodes:
        sources = str(node.attrs.get("data-source-ids", "")).split()
        classes = str(node.attrs.get("class", "")).split()
        owner = " ".join(sources) or parent_owner or ":".join(classes) or "scene"
        yield node, owner
        yield from _walk_nodes(node.children, owner)


def _geometry_record(node: SceneNode, owner: str) -> GeometryRecord | None:
    classes = tuple(str(node.attrs.get("class", "")).split())
    if "performance-mark-primitive" in classes or "page-background" in classes:
        return None
    bbox = _node_bbox(node)
    if bbox is None:
        return None
    sources = tuple(str(node.attrs.get("data-source-ids", "")).split())
    subject = str(node.attrs.get("data-geometry-owner", "")) or owner
    kind = str(
        node.attrs.get("data-span-kind", "") or (classes[0] if classes else node.tag)
    )
    return GeometryRecord(subject, kind, bbox, classes, sources)


def _overflow(
    node: SceneNode, record: GeometryRecord, width: float, height: float
) -> Iterator[GeometryIssue]:
    box = record.bbox
    bounds = box.x, box.y, box.width, box.height
    if (
        box.x < 0
        or box.y < 0
        or box.x + box.width > width + _GEOMETRY_EPSILON
        or box.y + box.height > height + _GEOMETRY_EPSILON
    ):
        yield GeometryIssue(
            kind="page-overflow",
            classes=record.classes,
            bbox=bounds,
            owner=record.owner,
        )
    start = node.attrs.get("data-content-start")
    end = node.attrs.get("data-content-end")
    if start is None or end is None:
        return
    if (
        box.x < float(start) - _GEOMETRY_EPSILON
        or box.x + box.width > float(end) + _GEOMETRY_EPSILON
    ):
        yield GeometryIssue(
            kind="measure-overflow",
            classes=record.classes,
            bbox=bounds,
            owner=record.owner,
        )


def _collisions(items: list[_Ink], *, events: bool) -> Iterator[GeometryIssue]:
    for (left, left_ink), (right, right_ink) in combinations(items, 2):
        if not events and left.owner == right.owner:
            continue
        if not _overlaps(left.bbox, right.bbox):
            continue
        if any(_overlaps(a, b) for a in left_ink for b in right_ink):
            yield GeometryIssue(
                kind="event-overlap" if events else "geometry-overlap",
                classes=tuple(sorted(set(left.classes + right.classes))),
                bbox=_union(left.bbox, right.bbox),
                owner=None if events else f"{left.owner}|{right.owner}",
            )


def _node_bbox(node: SceneNode) -> BBox | None:
    if node.geometry_bbox is not None:
        return node.geometry_bbox
    raw = node.attrs.get("data-bbox")
    if raw is not None:
        values = [float(value) for value in str(raw).split()]
        if len(values) == 4:
            return BBox(*values)
    if node.tag == "circle":
        cx = float(node.attrs.get("cx", 0))
        cy = float(node.attrs.get("cy", 0))
        radius = float(node.attrs.get("r", 0))
        return BBox(cx - radius, cy - radius, radius * 2, radius * 2)
    if node.tag == "line":
        x1 = float(node.attrs.get("x1", 0))
        x2 = float(node.attrs.get("x2", 0))
        y1 = float(node.attrs.get("y1", 0))
        y2 = float(node.attrs.get("y2", 0))
        stroke = float(node.attrs.get("stroke-width", 0)) / 2
        return BBox(
            min(x1, x2) - stroke,
            min(y1, y2) - stroke,
            abs(x2 - x1) + stroke * 2,
            abs(y2 - y1) + stroke * 2,
        )
    return None


def _overlaps(left: BBox, right: BBox) -> bool:
    return (
        left.x < right.x + right.width
        and right.x < left.x + left.width
        and left.y < right.y + right.height
        and right.y < left.y + left.height
    )


def _union(left: BBox, right: BBox) -> tuple[float, float, float, float]:
    x1 = min(left.x, right.x)
    y1 = min(left.y, right.y)
    x2 = max(left.x + left.width, right.x + right.width)
    y2 = max(left.y + left.height, right.y + right.height)
    return (x1, y1, x2 - x1, y2 - y1)
