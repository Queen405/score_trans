"""将正文区间投影到各分谱的小节号，供诊断和跳转使用。"""

from __future__ import annotations

from bisect import bisect_right
from typing import TYPE_CHECKING

from ..notation_types import ParsedJianpuPart, _Token, _utf16_length
from ..document.part_checks import _assign_measure_number_bases
from ..document.part_sections import part_ranges
from ..document.section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    _strip_page_marker_lines,
)

if TYPE_CHECKING:
    from .validation_session import ValidationSession


def _measure_number_spans(
    text: str,
    tokens: list[_Token] | None = None,
    *,
    session: ValidationSession,
) -> list[tuple[int, int, int]]:
    """各声部段的 (start_utf16, end_utf16, 连续起始小节号)。

    优先用 `parse_jianpu_parts` 的准确小节数；解析失败时（文档本身有语法错误，
    而这正是最需要正确小节号的场景）退化为按标记分段 + token 小节线估算。
    无标记文档返回空列表，`_relabel_measure_numbers` 会原样保留累计号。
    """
    if not (_PART_MARKER_START_RE.search(text) or _PAGE_MARKER_START_RE.search(text)):
        return []
    bounds = _part_bounds_from_markers(text)
    if not bounds:
        return []
    try:
        parts = session.parts(text)
    except Exception:  # noqa: BLE001 — 与 validate 第 2 轮解析的兜底对齐
        parts = []
    if len(parts) == len(bounds):
        _assign_measure_number_bases(parts)
        return [
            (part.body_start_utf16, part.body_end_utf16, part.measure_number_base)
            for part in parts
        ]
    return _estimate_measure_spans(text, bounds, tokens or [], session=session)


def _part_bounds_from_markers(text: str) -> list[tuple[int, int, bool]]:
    """从标记位置算出各声部的正文区间：代码点 (start, end, 是否本页第一个声部)。

    不依赖解析成功；切分规则与 `parse_jianpu_parts`（含 F2 的 @page 切断与页眉前移）一致。
    """
    pages = _find_page_markers(text)
    markers = list(_PART_MARKER_RE.finditer(text))
    return [
        (start, end, ordinal == 1)
        for start, end, _, ordinal in part_ranges(text, pages, markers)
    ]


def _estimate_measure_spans(
    text: str,
    bounds: list[tuple[int, int, bool]],
    tokens: list[_Token],
    *,
    session: ValidationSession,
) -> list[tuple[int, int, int]]:
    """解析失败时估算各声部段的连续起始号。

    整篇 `parse_jianpu_parts` 失败通常只因**某一段**有语法错误，所以这里逐段单独
    `parse_jianpu_score`：好的段能拿到准确的 `sum(repeat_count)`（含反复结构），
    只有真正坏掉的那段才回退到 token 累计号极差。这样坏段之前的页完全准确，
    R7 的偏差被限制在坏段所在的页。与准确路径一样按页取最大值推进。
    """
    measure_by_offset = [
        (token.start_utf16, int(token.measure))
        for token in tokens
        if token.start_utf16 is not None and token.measure
    ]
    spans: list[tuple[int, int, int]] = []
    cursor = 1
    page_counts: list[int] = []
    for start_cp, end_cp, is_page_first in bounds:
        start_utf16 = _utf16_length(text[:start_cp])
        end_utf16 = _utf16_length(text[:end_cp])
        if is_page_first and page_counts:
            cursor += max(page_counts)
            page_counts = []
        segment = _strip_page_marker_lines(text[start_cp:end_cp])
        count = session.estimate_count(segment)
        if count is None:
            inside = [
                value
                for offset, value in measure_by_offset
                if start_utf16 <= offset < end_utf16
            ]
            count = max(inside) - min(inside) + 1 if inside else 0
        spans.append((start_utf16, end_utf16, cursor))
        page_counts.append(count)
    return spans


def _tokens_by_part(
    tokens: list[_Token],
    spans: list[tuple[int, int, int]],
) -> list[list[_Token]]:
    """将每个词元分配给所属的声部，避免每段都扫描整份谱面。"""
    starts = [start for start, _, _ in spans]
    groups: list[list[_Token]] = [[] for _ in spans]
    for token in tokens:
        offset = token.start_utf16
        if offset is None or not token.measure:
            continue
        index = bisect_right(starts, offset) - 1
        if index >= 0 and offset < spans[index][1]:
            groups[index].append(token)
    return groups


def _relabel_measure_numbers(
    tokens: list[_Token],
    spans: list[tuple[int, int, int]],
) -> None:
    """把 token 的整篇累计小节号改写为按页连续的显示号（原地修改）。"""
    if not spans:
        return
    groups = _tokens_by_part(tokens, spans)
    for inside, (_, _, base) in zip(groups, spans, strict=True):
        if not inside:
            continue
        first = min(int(token.measure) for token in inside)
        for token in inside:
            token.measure = str(base + int(token.measure) - first)


def _relabel_part_error_measure(
    token: _Token, parsed: list[ParsedJianpuPart], page_index: int
) -> None:
    """报错前的完整页已经成功解析，直接使用实际跨度，不再重复估算整份文档。"""
    if token.measure and token.measure.isdigit():
        previous = [p for p in parsed if p.page_index < page_index]
        base = _assign_measure_number_bases(previous)
        token.measure = str(base + int(token.measure) - 1)
