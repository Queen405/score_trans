"""按声线管理圆滑线，先绘制内层，再将其轮廓纳入外层避让。"""

from __future__ import annotations

from dataclasses import replace

from .layout_types import _Anchor, _OpenSlur
from .scene import BBox, SceneNode, _union, PublicationScene
from .span_arcs import slur_path
from .span_sources import _register_span_node, _span_node
from .style import PublicationStyle


def _draw_slur(
    scene: PublicationScene,
    stack: list[_OpenSlur],
    index: int,
    target: _Anchor | float,
    style: PublicationStyle,
) -> None:
    slur = stack[index]
    start = slur.start
    continuing = isinstance(target, float)
    end = (
        _Anchor(target, start.y, BBox(target, start.y, 1, 1), start.event)
        if isinstance(target, float)
        else target
    )
    path, bounds = slur_path(start, end, style, continuing, slur.obstacles)
    node = _span_node(
        "slur", start, end, (path, bounds), (continuing, start.continuation_start)
    )
    scene.add(node)
    _register_span_node(scene, node)
    if index:
        stack[index - 1].obstacles.append(
            replace(bounds, y=bounds.y - 0.05 * style.note_size)
        )
    if index:
        stack[index - 1].staccatos.extend(slur.staccatos)
    else:
        for anchor in slur.staccatos:
            _raise_staccato(scene, anchor, bounds.y - style.note_size * 0.1)
    slur.staccatos.clear()
    slur.obstacles.clear()


def _route_slurs(
    scene: PublicationScene,
    stack: list[_OpenSlur],
    anchor: _Anchor,
    style: PublicationStyle,
) -> None:
    if stack and anchor.staccato_group is not None:
        stack[-1].staccatos.append(anchor)
    if anchor.event.slur_stop and stack:
        _draw_slur(scene, stack, len(stack) - 1, anchor, style)
        stack.pop()
    if stack:
        stack[-1].obstacles.extend(_inner_boxes(anchor))
    if anchor.event.slur_start:
        stack.append(_OpenSlur(anchor))
        if anchor.staccato_group is not None:
            stack[-1].staccatos.append(anchor)


def _finish_slurs(
    scene: PublicationScene,
    stack: list[_OpenSlur],
    right: float,
    style: PublicationStyle,
) -> None:
    for index in reversed(range(len(stack))):
        _draw_slur(scene, stack, index, right - 3.0, style)


def _staccato(group: SceneNode) -> SceneNode:
    return next(
        child for child in group.children if child.attrs.get("data-mark") == "staccato"
    )


def _inner_boxes(anchor: _Anchor) -> tuple[BBox, ...]:
    if anchor.staccato_group is None:
        return anchor.notation_boxes
    mark = _staccato(anchor.staccato_group)
    return tuple(
        box for box in anchor.notation_boxes if box.as_data() != mark.attrs["data-bbox"]
    )


def _raise_staccato(scene: PublicationScene, anchor: _Anchor, ceiling: float) -> None:
    """Keep the triangle and its hit area together after the arc is resolved."""
    group = anchor.staccato_group
    if group is None:
        return
    mark = _staccato(group)
    old = BBox(*map(float, str(mark.attrs["data-bbox"]).split()))
    dy = ceiling - old.y - old.height
    if dy >= 0:
        return
    moved = replace(old, y=old.y + dy)
    mark.attrs["transform"] = f"translate(0 {dy:g}) {mark.attrs['transform']}"
    mark.attrs["data-bbox"] = moved.as_data()
    group.ink_boxes = tuple(
        moved if b.as_data() == old.as_data() else b for b in group.ink_boxes
    )
    anchor.notation_boxes = tuple(
        moved if b.as_data() == old.as_data() else b for b in anchor.notation_boxes
    )
    anchor.bbox = _union(anchor.bbox, moved)
    group.attrs["data-bbox"] = anchor.bbox.as_data()
    scene.register_sources(str(group.attrs["data-source-ids"]).split(), anchor.bbox)
