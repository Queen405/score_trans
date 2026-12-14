"""跨音符记号的来源标记和命中区域。"""

from __future__ import annotations

from .layout_types import SpanLayout, _Anchor, _SPANNER_STROKE
from .primitives import _semantic_attrs
from .scene import BBox, PublicationScene, SceneNode


def _span_attrs(
    layout: SpanLayout, *, role: str = "note"
) -> dict[str, str | float | int]:
    attrs: dict[str, str | float | int] = {
        "data-bbox": layout.bbox.as_data(),
        "data-span-kind": layout.kind,
        "data-geometry-owner": f"span:{layout.kind}",
        **_semantic_attrs(role, list(layout.source_ids)),
    }
    if layout.continuation != "none":
        attrs["data-continuation"] = layout.continuation
    return attrs


def _register_span_node(scene: PublicationScene, node: SceneNode) -> None:
    raw_bbox = node.attrs.get("data-bbox")
    raw_ids = node.attrs.get("data-source-ids")
    if not raw_bbox or not raw_ids:
        return
    values = [float(value) for value in str(raw_bbox).split()]
    if len(values) != 4:
        return
    scene.register_sources(
        str(raw_ids).split(), BBox(values[0], values[1], values[2], values[3])
    )


def _span_node(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    geometry: tuple[str, BBox],
    continuation_flags: tuple[bool, bool],
) -> SceneNode:
    d, bounds = geometry
    continuation, continuation_start = continuation_flags
    source_ids = tuple(
        dict.fromkeys(
            [
                *start.event.source_roles.get(f"{kind}_start", []),
                *end.event.source_roles.get(f"{kind}_stop", []),
            ]
        )
    )

    layout = SpanLayout(
        kind,
        bounds,
        source_ids,
        "end" if continuation else "start" if continuation_start else "none",
    )
    attrs: dict[str, str | float | int] = {
        "class": "trill-wavy" if kind == "trill" else kind,
        "d": d,
        **_span_attrs(layout, role=kind),
    }
    if kind == "slide":
        attrs["stroke-width"] = _SPANNER_STROKE
    if continuation:
        attrs["data-continuation"] = "end"
    elif continuation_start:
        attrs["data-continuation"] = "start"
    return SceneNode("path", attrs)
