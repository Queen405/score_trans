"""测量标题、调拍与速度。首页和续页分别保留页眉高度。"""

from __future__ import annotations

import unicodedata
from dataclasses import replace
from typing import Literal

from ....models.common.errors import RenderError
from ....models.score import (
    DEFAULT_TEMPO,
    JianpuScore,
)
from .fonts import (
    font_registry,
    publication_text_font,
    publication_text_weight,
)
from .layout_types import _PageHeaders
from .measure_boxes import _nodes_ink_bbox
from .primitives import _line, _text
from .scene import PublicationScene, SceneNode
from .style import PublicationStyle


def _ink_width(text: str, size: float, cls: str) -> float:
    left, _, right, _ = font_registry().ink_bounds(
        text, size, publication_text_weight(cls), font=publication_text_font(cls)
    )
    return right - left


def _fitting_prefix(
    text: str, width: float, size: float, cls: str, suffix: str = ""
) -> int:
    low, high = 0, len(text) + 1
    while high - low > 1:
        middle = (low + high) // 2
        if _ink_width(text[:middle].rstrip() + suffix, size, cls) <= width:
            low = middle
        else:
            high = middle
    while 0 < low < len(text) and unicodedata.combining(text[low]):
        low -= 1
    return low


def _wrap_title(text: str, width: float, size: float, cls: str) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        pair = ""
        while _ink_width(paragraph, size, cls) > width:
            pair = paragraph
            count = _fitting_prefix(paragraph, width, size, cls)
            if not count:
                raise RenderError("标题字形超出页面可用宽度，请缩小标题字号或页边距")
            word_break = paragraph.rfind(" ", 0, count + 1)
            if word_break > count / 2:
                count = word_break
            lines.append(paragraph[:count].rstrip())
            paragraph = paragraph[count:].lstrip()
        if (
            pair
            and _ink_width(paragraph, size, cls)
            < _ink_width(lines[-1], size, cls) * 0.35
        ):
            lines[-1], paragraph = _balance_title_pair(
                pair, lines[-1], paragraph, width, size, cls
            )
        lines.append(paragraph)
    return lines


def _balance_title_pair(
    text: str, first: str, last: str, width: float, size: float, cls: str
) -> tuple[str, str]:
    """Move the last break earlier when wrapping leaves a very short tail."""
    best = abs(_ink_width(first, size, cls) - _ink_width(last, size, cls))
    lines = (first, last)
    for index in range(1, len(first)):
        previous, following = text[index - 1], text[index]
        if not (
            previous.isspace()
            or following.isspace()
            or unicodedata.east_asian_width(previous) in {"W", "F"}
            or unicodedata.east_asian_width(following) in {"W", "F"}
        ):
            continue
        left, right = text[:index].rstrip(), text[index:].lstrip()
        if not left or not right or unicodedata.combining(right[0]):
            continue
        if left[-1] in "（《「『【" or right[0] in "）》」』】、。，；：！？":
            continue
        a, b = _ink_width(left, size, cls), _ink_width(right, size, cls)
        if max(a, b) <= width and abs(a - b) < best:
            best, lines = abs(a - b), (left, right)
    return lines


def _bounded_text(
    cls: str,
    x: float,
    baseline: float,
    value: str,
    size: float,
    left: float,
    right: float,
    *,
    anchor: Literal["start", "middle", "end"] = "start",
    attrs: dict[str, str | float | int] | None = None,
    weight: int | None = None,
) -> SceneNode:
    registry = font_registry()
    weight = weight if weight is not None else publication_text_weight(cls)
    font = publication_text_font(cls)
    ink_left, _, ink_right, _ = registry.ink_bounds(value, size, weight, font=font)
    advance = registry.measure(value, size, weight, font=font)
    offset = advance / 2 if anchor == "middle" else advance if anchor == "end" else 0.0
    x = max(left - ink_left + offset, min(x, right - ink_right + offset))
    return _text(
        cls, x, baseline, value, size, anchor=anchor, attrs=attrs, weight=weight
    )


def _score_meta_block(
    score: JianpuScore,
    style: PublicationStyle,
    left: float,
    right: float,
    top: float,
) -> tuple[SceneNode, float]:
    """Place key and stacked meter on one line and tempo below."""
    registry = font_registry()
    font = style.note_font_face
    weight = style.score_label_weight
    key = f"1={score.target_key}"
    numerator = str(score.beats)
    denominator = str(score.beat_type)
    tempo = f"♩ = {score.tempo or DEFAULT_TEMPO}"
    meter_ratio = 0.72
    key_advance = registry.measure(key, 1.0, weight, font=font)
    meter_advance = max(
        registry.measure(value, meter_ratio, weight, font=font)
        for value in (numerator, denominator)
    )
    tempo_advance = registry.measure(tempo, 1.0, weight, font=font)
    unit_width = max(key_advance + meter_advance + 0.44, tempo_advance)
    size = min(style.meta_size, max(1.0, right - left - 2.0) / unit_width)
    meter_size = size * meter_ratio
    line_width = min(style.stroke_width * 0.65, meter_size * 0.14)
    gap = meter_size * 0.08
    num_left, num_top, num_right, num_bottom = registry.ink_bounds(
        numerator, meter_size, weight, font=font
    )
    den_left, den_top, den_right, den_bottom = registry.ink_bounds(
        denominator, meter_size, weight, font=font
    )
    key_left, key_top, key_right, key_bottom = registry.ink_bounds(
        key, size, weight, font=font
    )
    meter_width = max(num_right - num_left, den_right - den_left) + 2 * gap
    meter_x = left + key_right - key_left + size * 0.26
    meter_center = meter_x + meter_width / 2
    bar_y = top + num_bottom - num_top + gap + line_width / 2
    den_y = bar_y + line_width / 2 + gap - den_top
    key_y = bar_y - (key_top + key_bottom) / 2
    tempo_left, tempo_top, _, _ = registry.ink_bounds(tempo, size, weight, font=font)
    tempo_y = max(key_y + key_bottom, den_y + den_bottom) + size * 0.26 - tempo_top
    children = [
        _text("score-key", left - key_left, key_y, key, size, font=font, weight=weight),
        _text(
            "score-meter-numerator",
            meter_center - (num_left + num_right) / 2,
            top - num_top,
            numerator,
            meter_size,
            font=font,
            weight=weight,
        ),
        _line(
            "score-meter-rule", meter_x, bar_y, meter_x + meter_width, bar_y, line_width
        ),
        _text(
            "score-meter-denominator",
            meter_center - (den_left + den_right) / 2,
            den_y,
            denominator,
            meter_size,
            font=font,
            weight=weight,
        ),
        _text(
            "score-tempo",
            left - tempo_left,
            tempo_y,
            tempo,
            size,
            font=font,
            weight=weight,
        ),
    ]
    bbox = _nodes_ink_bbox(children)
    if bbox is None:
        raise RenderError("无法计算谱首调号、拍号和速度的位置")
    return SceneNode(
        "g",
        {
            "class": "score-meta",
            "aria-label": f"{key}    {numerator}/{denominator}    {tempo.replace(' ', '')}",
            "data-bbox": bbox.as_data(),
            "data-font-weight": weight,
        },
        children=children,
    ), bbox.y + bbox.height


def _plan_page_headers(
    style: PublicationStyle,
    title: str,
    score: JianpuScore,
    *,
    show_title: bool,
) -> tuple[_PageHeaders, PublicationStyle]:
    if not show_title:
        return _PageHeaders(), style
    left = max(1.0, style.margin_left)
    right = min(style.page_width - 1.0, style.page_width - style.margin_right)
    top = style.margin_top
    title_width = right - left
    lines = _wrap_title(title, title_width, style.title_size, "score-title")
    title_bottom = top
    nodes: list[SceneNode] = []
    for index, line in enumerate(lines):
        cls = "score-title" if len(lines) == 1 else "score-title-line"
        _, ink_top, _, ink_bottom = font_registry().ink_bounds(
            line, style.title_size, 700
        )
        baseline = (
            max(top + 26.0, 1.0 - ink_top)
            if index == 0
            else title_bottom + style.title_size * 0.14 - ink_top
        )
        nodes.append(
            _bounded_text(
                cls,
                style.page_width / 2,
                baseline,
                line,
                style.title_size,
                left,
                right,
                anchor="middle",
            )
        )
        title_bottom = baseline + ink_bottom
    title_node = (
        nodes[0]
        if len(nodes) == 1
        else SceneNode(
            "g", {"class": "score-title", "aria-label": title}, children=nodes
        )
    )
    meta, meta_bottom = _score_meta_block(
        score, style, left, right, max(top + 52.0, title_bottom + 8.0)
    )
    first = (title_node, meta)
    first_height = max(style.title_block_height, meta_bottom - top + 5.0)

    continuation: tuple[SceneNode, ...] = ()
    continuation_height = style.continuation_header_height
    if title:
        cls = "continuation-title"
        label = " ".join(title.splitlines())
        if _ink_width(label, style.annotation_size, cls) > title_width:
            label = (
                label[
                    : _fitting_prefix(
                        label, title_width, style.annotation_size, cls, "…"
                    )
                ].rstrip()
                + "…"
            )
        _, ink_top, _, ink_bottom = font_registry().ink_bounds(
            label, style.annotation_size
        )
        y = max(top + 12.0, 1.0 - ink_top)
        continuation = (
            _bounded_text(
                cls,
                left,
                y,
                label,
                style.annotation_size,
                left,
                right,
                attrs={"aria-label": title},
            ),
        )
        continuation_height = max(continuation_height, y + ink_bottom - top + 3.0)
    return _PageHeaders(first, continuation), replace(
        style,
        title_block_height=first_height,
        continuation_header_height=continuation_height,
    )


def _page_chrome(
    scene: PublicationScene,
    style: PublicationStyle,
    headers: _PageHeaders,
    page_index: int,
    *,
    show_page_number: bool = True,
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
    if show_page_number:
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
