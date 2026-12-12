"""将正文区间投影到各分谱的小节号，供诊断和跳转使用。"""

from __future__ import annotations

from .jianpu_text import _ValidationSession
from .notation_types import _Token, _utf16_length
from .part_checks import _assign_measure_number_bases
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    _strip_page_marker_lines,
)


def _measure_number_spans(
    text: str,
    tokens: list[_Token] | None = None,
    *,
    session: _ValidationSession,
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
    page_markers = _find_page_markers(text)
    markers = list(_PART_MARKER_RE.finditer(text))
    bounds: list[tuple[int, int, bool]] = []
    current_page_start = -1
    pending_header_start: int | None = None
    for index, match in enumerate(markers):
        preceding_pages = [pm for pm in page_markers if pm.start < match.start()]
        page_start = preceding_pages[-1].start if preceding_pages else -1
        is_page_first = page_start != current_page_start
        current_page_start = page_start
        start = match.end()
        if text[start : start + 2] == "\r\n":
            start += 2
        elif start < len(text) and text[start] in {"\n", "\r"}:
            start += 1
        if pending_header_start is not None:
            start = min(start, pending_header_start)
            pending_header_start = None
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        next_page_start = next(
            (pm.start for pm in page_markers if start < pm.start < end),
            None,
        )
        if next_page_start is not None:
            end = next_page_start
            header_newline = text.find("\n", next_page_start)
            pending_header_start = (
                len(text) if header_newline < 0 else header_newline + 1
            )
        bounds.append((start, end, is_page_first))
    return bounds


def _estimate_measure_spans(
    text: str,
    bounds: list[tuple[int, int, bool]],
    tokens: list[_Token],
    *,
    session: _ValidationSession,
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


def _relabel_measure_numbers(
    tokens: list[_Token],
    spans: list[tuple[int, int, int]],
) -> None:
    """把 token 的整篇累计小节号改写为按页连续的显示号（原地修改）。"""
    if not spans:
        return
    for start, end, base in spans:
        inside = [
            token
            for token in tokens
            if token.start_utf16 is not None
            and token.measure
            and start <= token.start_utf16 < end
        ]
        if not inside:
            continue
        first = min(int(token.measure) for token in inside)
        for token in inside:
            token.measure = str(base + int(token.measure) - first)


def _relabel_part_error_measure(
    text: str, token: _Token, *, session: _ValidationSession
) -> None:
    """把第二轮按声部分段解析抛错的段内局部小节号改写为按页连续显示号。

    无标记文档整篇解析，局部号即显示号，直接返回；有标记时用
    `_measure_number_spans` 的分段（解析失败自动退化逐段估算；第二轮按
    文档序抛错，出错段之前的段可解析成功，base 精确）定位 token 所在段。
    """
    if token.start_utf16 is None or not (token.measure or "").isdigit():
        return
    for start, end, base in _measure_number_spans(text, [], session=session):
        if start <= token.start_utf16 < end:
            token.measure = str(base + int(token.measure) - 1)
            return
