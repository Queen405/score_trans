"""场景中的文字、线和圆点。坐标相对于整页，字号由当前样式决定。"""

from __future__ import annotations

from typing import Literal

from .fonts import (
    FontFace,
    font_registry,
    publication_text_font,
    publication_text_weight,
)
from .geometry import (
    InkBox,
)
from .scene import BBox, SceneNode


def _text_width(text: str, font_size: float) -> float:
    return font_registry().measure(text, font_size)


def _sheared_text_ink(ink: InkBox, shear_x: float) -> InkBox:
    top_shift = shear_x * ink.top
    bottom_shift = shear_x * ink.bottom
    return InkBox(
        ink.left + min(top_shift, bottom_shift),
        ink.top,
        ink.right + max(top_shift, bottom_shift),
        ink.bottom,
    )


def _text(
    cls: str,
    x: float,
    y: float,
    value: str,
    size: float,
    *,
    anchor: Literal["start", "middle", "end"] = "start",
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    shear_x: float = 0.0,
    font: FontFace | None = None,
    weight: int | None = None,
    attrs: dict[str, str | float | int] | None = None,
    interaction_bbox: BBox | None = None,
    glyph_text: str | None = None,
) -> SceneNode:
    node_attrs: dict[str, str | float | int] = {
        "class": cls,
        "x": x,
        "y": y,
        "font-size": size,
        "text-anchor": anchor,
    }
    if font is not None:
        node_attrs["data-font-face"] = font
    if weight is not None:
        node_attrs["data-font-weight"] = weight
    weight = weight if weight is not None else publication_text_weight(cls)
    font = font or publication_text_font(cls)
    registry = font_registry()
    ink_value = glyph_text or value
    ink_left, ink_top, ink_right, ink_bottom = registry.ink_bounds(
        ink_value, size, weight, font=font
    )
    advance = registry.measure(ink_value, size, weight, font=font)
    offset = (
        -advance * scale_x / 2
        if anchor == "middle"
        else -advance * scale_x
        if anchor == "end"
        else 0.0
    )
    local_ink = InkBox(
        offset + ink_left * scale_x,
        ink_top * scale_y,
        offset + ink_right * scale_x,
        ink_bottom * scale_y,
    )
    if shear_x:
        local_ink = _sheared_text_ink(local_ink, shear_x)
        node_attrs["data-shear-x"] = shear_x
    ink = BBox(x + local_ink.left, y + local_ink.top, local_ink.width, local_ink.height)
    node_attrs["data-bbox"] = (interaction_bbox or ink).as_data()
    if scale_x != 1.0:
        node_attrs["data-scale-x"] = scale_x
    if scale_y != 1.0:
        node_attrs["data-scale-y"] = scale_y
    node_attrs.update(attrs or {})
    return SceneNode(
        "text",
        node_attrs,
        value,
        geometry_bbox=ink if interaction_bbox is not None else None,
        glyph_text=glyph_text,
    )


def _semantic_attrs(role: str, source_ids: list[str]) -> dict[str, str]:
    unique = list(dict.fromkeys(source_id for source_id in source_ids if source_id))
    if not unique:
        return {}
    return {"data-source-role": role, "data-source-ids": " ".join(unique)}


def _line(
    cls: str, x1: float, y1: float, x2: float, y2: float, width: float
) -> SceneNode:
    return SceneNode(
        "line",
        {"class": cls, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "stroke-width": width},
    )


def _circle(
    cls: str,
    cx: float,
    cy: float,
    radius: float,
    fill: bool = False,
    attrs: dict[str, str | float | int] | None = None,
) -> SceneNode:
    node_attrs: dict[str, str | float | int] = {
        "class": cls,
        "cx": cx,
        "cy": cy,
        "r": radius,
    }
    if fill:
        node_attrs["fill"] = "#171717"
    node_attrs.update(attrs or {})
    return SceneNode("circle", node_attrs)
