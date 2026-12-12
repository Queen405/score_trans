"""基础 SVG 图元和实际墨迹边界，供标记测量与最终绘制共用。"""

from __future__ import annotations

from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path

from ....models.common.errors import RenderError
from .scene import BBox, SceneNode

_BASE_SIZE = 15.0


def _path(
    d: str,
    *,
    fill: str = "none",
    stroke: str = "#171717",
    stroke_width: float = 1.7,
    role: str,
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if fill == "none":
        classes += " performance-mark-stroke technique-mark"
    else:
        classes += " performance-mark-fill"
    return SceneNode(
        "path",
        {
            "class": classes,
            "d": d,
            "stroke": stroke,
            "stroke-width": stroke_width,
            "fill": fill,
        },
    )


def _line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    role: str,
    width: float = 1.7,
) -> SceneNode:
    return SceneNode(
        "line",
        {
            "class": f"performance-mark-primitive {role} performance-mark-stroke technique-mark",
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
            "stroke": "#171717",
            "stroke-width": width,
            "fill": "none",
        },
    )


def _circle(
    cx: float,
    cy: float,
    radius: float,
    *,
    role: str,
    fill: str = "none",
    width: float = 1.7,
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if fill == "none":
        classes += " performance-mark-stroke technique-mark"
    else:
        classes += " performance-mark-fill"
    return SceneNode(
        "circle",
        {
            "class": classes,
            "cx": cx,
            "cy": cy,
            "r": radius,
            "stroke": "#171717",
            "stroke-width": width,
            "fill": fill,
        },
    )


def _text(
    value: str, *, role: str, font_size: float = _BASE_SIZE, music: bool = False
) -> SceneNode:
    classes = f"performance-mark-primitive {role}"
    if music:
        classes += " music-symbol"
    return SceneNode(
        "text",
        {
            "class": classes,
            "x": 0,
            "y": 0,
            "font-size": font_size,
            "text-anchor": "middle",
        },
        value,
    )


def _primitive_bounds(nodes: list[SceneNode]) -> BBox:
    bounds: BBox | None = None
    for node in nodes:
        tag = node.tag
        stroke = float(node.attrs.get("stroke-width", 0)) / 2
        if tag == "path":
            pen = BoundsPen(None)
            parse_path(str(node.attrs["d"]), pen)
            if pen.bounds is None:
                continue
            left, top, right, bottom = pen.bounds
            current = BBox(
                left - stroke,
                top - stroke,
                right - left + stroke * 2,
                bottom - top + stroke * 2,
            )
        elif tag == "line":
            x1 = float(node.attrs["x1"])
            y1 = float(node.attrs["y1"])
            x2 = float(node.attrs["x2"])
            y2 = float(node.attrs["y2"])
            current = BBox(
                min(x1, x2) - stroke,
                min(y1, y2) - stroke,
                abs(x2 - x1) + stroke * 2,
                abs(y2 - y1) + stroke * 2,
            )
        elif tag == "circle":
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            radius = float(node.attrs["r"]) + stroke
            current = BBox(cx - radius, cy - radius, radius * 2, radius * 2)
        elif tag == "ellipse":
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            rx = float(node.attrs["rx"]) + stroke
            ry = float(node.attrs["ry"]) + stroke
            current = BBox(cx - rx, cy - ry, rx * 2, ry * 2)
        else:
            continue
        bounds = current if bounds is None else _union(bounds, current)
    if bounds is None:
        raise RenderError("演奏标记没有可见图元")
    return bounds


def _union(left: BBox, right: BBox) -> BBox:
    x = min(left.x, right.x)
    y = min(left.y, right.y)
    right_edge = max(left.x + left.width, right.x + right.width)
    bottom_edge = max(left.y + left.height, right.y + right.height)
    return BBox(x, y, right_edge - x, bottom_edge - y)
