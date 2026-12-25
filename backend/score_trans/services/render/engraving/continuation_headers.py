"""续页标题、当前调拍提示与页面背景装饰。"""

from __future__ import annotations

from dataclasses import dataclass

from ....domain.notation.measure_meter import effective_meter
from .fonts import font_registry
from .header_text import (
    _BoundedTextStyle,
    _bounded_text,
    _fitting_prefix,
    _ink_width,
)
from .layout_types import _PageHeaders, _System
from .primitives import _text
from .scene import PublicationScene, SceneNode
from .style import PublicationStyle


@dataclass(frozen=True, slots=True)
class _PageChromeOptions:
    show_page_number: bool = True
    systems: list[_System] | None = None


def _plan_continuation(
    style: PublicationStyle,
    title: str,
    left: float,
    right: float,
    top: float,
) -> tuple[tuple[SceneNode, ...], float]:
    height = max(style.continuation_header_height, 2 * style.annotation_size + 8.0)
    if not title:
        return (), height
    cls = "continuation-title"
    label = " ".join(title.splitlines())
    if _ink_width(label, style.annotation_size, cls) > right - left:
        count = _fitting_prefix(label, right - left, style.annotation_size, cls, "…")
        label = label[:count].rstrip() + "…"
    _, ink_top, _, ink_bottom = font_registry().ink_bounds(label, style.annotation_size)
    y = max(top + 12.0, 1.0 - ink_top)
    node = _bounded_text(
        left,
        y,
        label,
        _BoundedTextStyle(
            cls, style.annotation_size, left, right, attrs={"aria-label": title}
        ),
    )
    return (node,), max(height, y + ink_bottom - top + 3.0)


def _continuation_meta(
    systems: list[_System], style: PublicationStyle
) -> SceneNode | None:
    measure = next(
        (
            item
            for system in systems
            for cell in system.cells
            for item in cell.measures
            if item is not None
        ),
        None,
    )
    if measure is None:
        return None
    beats, beat_type = effective_meter(measure)
    label = f"1={measure.target_key}    {beats}/{beat_type}"
    return _text(
        "continuation-meta",
        style.margin_left,
        style.margin_top + style.continuation_header_height - 3.0,
        label,
        style.annotation_size,
        attrs={"aria-label": label},
    )


def _page_chrome(
    scene: PublicationScene,
    style: PublicationStyle,
    headers: _PageHeaders,
    page_index: int,
    options: _PageChromeOptions = _PageChromeOptions(),
) -> None:
    scene.add(
        SceneNode(
            "rect",
            {
                "class": "page-background",
                "x": 0,
                "y": 0,
                "width": style.page_width,
                "height": style.page_height,
            },
        )
    )
    for node in headers.first if page_index == 0 else headers.continuation:
        scene.add(node)
    if page_index > 0 and options.systems and (headers.first or headers.continuation):
        meta = _continuation_meta(options.systems, style)
        if meta is not None:
            scene.add(meta)
    if options.show_page_number:
        scene.add(
            _text(
                "annotation page-number",
                style.page_width / 2,
                style.page_height - 24,
                str(page_index + 1),
                style.annotation_size,
                anchor="middle",
            )
        )
