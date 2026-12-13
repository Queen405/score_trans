"""按墨迹框汇总小节点击范围，保留源页内的 UTF-16 区间。"""

from __future__ import annotations

from ....models.score import (
    Measure,
)
from .scene import BBox, MeasureBox, PublicationScene, SceneNode


def _register_measure_box(
    scene: PublicationScene,
    *,
    index: int,
    part_index: int,
    x: float,
    width: float,
    bar_top: float,
    bar_bottom: float,
    nodes: list[SceneNode],
    measure: Measure,
) -> None:
    """Record the clickable area of the measure just drawn.

    The system layout knows the horizontal span and staff extent; the ink union
    adds lyrics, annotations and octave dots that extend past the staff.
    """
    ink = _nodes_ink_bbox(nodes)
    top = min(ink.y, bar_top) if ink is not None else bar_top
    bottom = max(ink.y + ink.height, bar_bottom) if ink is not None else bar_bottom
    # Ending brackets, tuplets and measure numbers sit above the staff.
    top -= 26.0
    bottom += 6.0
    scene.measure_boxes.append(
        MeasureBox(
            index=index,
            part_index=part_index,
            x=x,
            y=top,
            width=width,
            height=bottom - top,
            source_page_index=measure.source_page_index,
            source_start=measure.source_start_utf16,
            source_end=measure.source_end_utf16,
            key=measure.source_key,
            display_accidentals=measure.display_accidentals,
            display_voices=measure.display_voices,
            display_key=measure.display_key,
            beats=measure.beats_per_measure,
            beat_type=measure.beat_type,
        )
    )


def _nodes_ink_bbox(nodes: list[SceneNode]) -> BBox | None:
    boxes = [box for node in nodes if (box := _scene_node_bbox(node)) is not None]
    if not boxes:
        return None
    left = min(box.x for box in boxes)
    top = min(box.y for box in boxes)
    right = max(box.x + box.width for box in boxes)
    bottom = max(box.y + box.height for box in boxes)
    return BBox(left, top, right - left, bottom - top)


def _scene_node_bbox(node: SceneNode) -> BBox | None:
    boxes = list(node.ink_boxes)
    if node.geometry_bbox is not None:
        boxes.append(node.geometry_bbox)
    raw = node.attrs.get("data-bbox")
    if raw is not None:
        try:
            values = [float(value) for value in str(raw).split()]
        except ValueError:
            values = []
        if len(values) == 4:
            boxes.append(BBox(*values))
    if node.tag == "line":
        try:
            x1 = float(node.attrs["x1"])
            y1 = float(node.attrs["y1"])
            x2 = float(node.attrs["x2"])
            y2 = float(node.attrs["y2"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
    elif node.tag == "circle":
        try:
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            radius = float(node.attrs["r"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(cx - radius, cy - radius, radius * 2, radius * 2))
    elif node.tag == "rect":
        try:
            rx = float(node.attrs["x"])
            ry = float(node.attrs["y"])
            rw = float(node.attrs["width"])
            rh = float(node.attrs["height"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(rx, ry, rw, rh))
    for child in node.children:
        child_box = _scene_node_bbox(child)
        if child_box is not None:
            boxes.append(child_box)
    if not boxes:
        return None
    left = min(box.x for box in boxes)
    top = min(box.y for box in boxes)
    right = max(box.x + box.width for box in boxes)
    bottom = max(box.y + box.height for box in boxes)
    return BBox(left, top, right - left, bottom - top)
