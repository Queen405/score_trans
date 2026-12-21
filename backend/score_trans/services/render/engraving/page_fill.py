"""分页后统一缩放，按组分配每页剩余高度。缓存中的原始声部布局不变。"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from .layout_types import _System
from .page_headers import _plan_page_headers
from .pagination import _page_system_positions, _pagination_bottom
from .style import PublicationStyle

if TYPE_CHECKING:
    from .document_layout import DocumentLayout


def _target(style: PublicationStyle) -> float:
    return min(
        style.page_height * style.page_fill_ratio,
        style.content_bottom - style.margin_top,
        _pagination_bottom(style) - style.margin_top,
    )


def _positions(layout: DocumentLayout, index: int) -> tuple[list[float], float]:
    return _page_system_positions(
        layout.pages[index],
        replace(layout.style, balance_systems=False),
        page_index=index,
        page_count=len(layout.pages),
        show_title=layout.first_header,
        fixed_pitch=layout.fixed_pitch,
    )


def _scale_document(
    layout: DocumentLayout, factor: float, title: str, show_title: bool
) -> DocumentLayout:
    """放大排版坐标空间，输出时以相同比例缩回原纸张，固定每行小节归属。"""
    style = layout.style
    fitted = replace(
        style,
        page_height=style.page_height / factor,
        page_width=style.page_width / factor,
        margin_top=style.margin_top / factor,
        margin_bottom=style.margin_bottom / factor,
        margin_left=style.margin_left / factor,
        margin_right=style.margin_right / factor,
        footer_clearance=style.footer_clearance / factor,
        header_system_gap=style.header_system_gap / factor,
    )
    for page in layout.pages:
        for system in page:
            system.widths = [w / factor for w in system.widths]
    headers, fitted = _plan_page_headers(
        fitted, title, layout.parts[0][0], show_title=show_title
    )
    return replace(layout, style=fitted, headers=headers, fit_scale=factor)


def _spread_parts(system: _System, weights: list[float], unit: float) -> float:
    shift = 0.0
    for part, weight in zip(system.parts[1:], weights, strict=True):
        shift += unit * weight
        part.offset += shift
    system.height += shift
    if system.vertical:
        system.vertical = replace(system.vertical, below=system.vertical.below + shift)
    return shift


def _fill_page(layout: DocumentLayout, index: int) -> list[float]:
    systems = layout.pages[index]
    origins, bottom = _positions(layout, index)
    available = _target(layout.style) + layout.style.margin_top - bottom
    if not systems or available <= 0:
        return origins
    if len(layout.parts) == 1:
        gaps = max(1, len(systems) - 1)
        cap = (
            0.0
            if not layout.style.max_system_fill_extra
            else layout.style.note_size * 5
        )
        extra = min(available / gaps * 0.75, cap)
        return [y + i * extra for i, y in enumerate(origins)]
    same = {i for start, end in layout.part_groups for i in range(start + 1, end)}
    weights = [1.0 if i in same else 1.8 for i in range(1, len(systems[0].parts))]
    if layout.style.part_gap_is_absolute and not layout.style.part_gap:
        weights = [0.0] * len(weights)
    total = sum(weights) * len(systems) + 3 * (len(systems) - 1)
    if not total:
        return origins
    # 极少量谱行或声部不强行铺满整张纸。
    unit = min(available / total, layout.style.note_size * 2)
    shift = 0.0
    for i, system in enumerate(systems):
        origins[i] += shift
        shift += _spread_parts(system, weights, unit) + 3 * unit
    return origins


def balance_pages(
    layout: DocumentLayout, title: str, show_title: bool
) -> DocumentLayout:
    style = layout.style
    used = max(
        _positions(layout, i)[1] - style.margin_top for i in range(len(layout.pages))
    )
    target = _target(style)
    gap = style.header_system_gap
    if used > target > gap:
        layout = _scale_document(
            layout, (target - gap) / (used - gap), title, show_title
        )
    origins = [_fill_page(layout, i) for i in range(len(layout.pages))]
    return replace(layout, page_origins=origins)
