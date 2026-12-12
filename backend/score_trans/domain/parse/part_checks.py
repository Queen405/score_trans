"""跨声部校验小节跨度、反复房子及节拍。"""

from __future__ import annotations

from collections.abc import Iterator

from ...models.common.messages import LocalizedMessage, msg
from ...models.score import Measure
from ...models.syntax.schemas import (
    SyntaxDiagnostic,
)
from ..endings import ending_spans
from ..measure_counts import find_measure_count_mismatch
from ..playback_timeline import find_house_number_mismatch
from .notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    JianpuSyntaxError,
    ParsedJianpuPart,
    _source_token,
    _TextPositionIndex,
    _Token,
)
from .section_markers import _PART_MARKER_RE


def _assign_measure_number_bases(
    parts: list[ParsedJianpuPart],
    *,
    initial_measure_number: int = 1,
) -> None:
    """为每个 part 写入整篇文档内的连续起始小节号（F3）。

    规则与渲染路径 `exec/render/actions.py:_render_batch_multi_part`
    及前端 `jianpuPageSections.ts:walkJianpuMeasures` 完全一致：
    按页推进，每页取该页各声部「小节数（含 repeat_count）」的最大值累加，
    页内所有声部共用同一个起始号。
    """
    cursor = initial_measure_number
    for _page_index, group in _iter_page_part_groups(parts):
        span = max(
            (
                sum(measure.repeat_count for measure in part.score.measures)
                for part in group
            ),
            default=0,
        )
        for part in group:
            part.measure_number_base = cursor
        cursor += span


def _measure_duration_diagnostics(
    positions: _TextPositionIndex,
    parts: list[ParsedJianpuPart],
    *,
    excluded_ranges: list[tuple[int, int]] | None = None,
) -> list[SyntaxDiagnostic]:
    diagnostics: list[SyntaxDiagnostic] = []
    excluded_ranges = excluded_ranges or []
    for part in parts:
        measure_scope_start: int | None = None
        for measure_index, measure in enumerate(part.score.measures, start=1):
            previous_end = measure_scope_start
            if measure.source_end_utf16 is not None:
                measure_scope_start = measure.source_end_utf16
            if measure.validation_errors:
                start = measure.source_start_utf16
                end = measure.source_end_utf16
                if start is None or end is None:
                    continue
                scope_start = (
                    previous_end
                    if previous_end is not None
                    else positions.line_start(start)
                )
                if any(
                    scope_start < excluded_end and end > excluded_start
                    for excluded_start, excluded_end in excluded_ranges
                ):
                    continue
                line, column = positions.line_column(start)
                measure_number = (
                    part.measure_number_base
                    + (measure.display_number or measure_index)
                    - 1
                )
                message = measure_duration_message(measure)
                diagnostics.append(
                    SyntaxDiagnostic(
                        id=(
                            "syntax-warning-measure-duration-"
                            f"{part.part_index}-{measure_index}-{start}-{end}"
                        ),
                        message=message,
                        line=line,
                        column=column,
                        start=start,
                        end=end,
                        severity="warning",
                        measure=str(measure_number),
                    )
                )
    return diagnostics


def _ending_nested_repeat_warnings(
    positions: _TextPositionIndex, parts: list[ParsedJianpuPart]
) -> list[SyntaxDiagnostic]:
    """跳房子内嵌套反复的 warning（房子起始小节的 |: 不算嵌套）。

    播放展开对嵌套反复内的房子只能线性处理，提前提示而不是静默跳错。
    """
    warnings: list[SyntaxDiagnostic] = []
    for part in parts:
        measures = part.score.measures
        for span in ending_spans(measures):
            for measure_index in range(span.start + 1, span.stop + 1):
                measure = measures[measure_index]
                if not measure.repeat_start:
                    continue
                start = measure.source_start_utf16
                end = measure.source_end_utf16
                if start is None or end is None:
                    continue
                line, column = positions.line_column(start)
                number = (
                    part.measure_number_base
                    + (measure.display_number or measure_index + 1)
                    - 1
                )
                warnings.append(
                    SyntaxDiagnostic(
                        id=(
                            "syntax-warning-nested-ending-repeat-"
                            f"{part.part_index}-{measure_index}-{start}-{end}"
                        ),
                        message=msg("diagnostic.nestedRepeat"),
                        line=line,
                        column=column,
                        start=start,
                        end=end,
                        severity="warning",
                        measure=str(number),
                    )
                )
    return warnings


def measure_duration_message(measure: Measure) -> LocalizedMessage:
    actual, target = measure.span_duration, measure.duration
    key = "diagnostic.underfull" if actual < target else "diagnostic.overfull"
    return msg(key, actual=str(actual), target=str(target))


def _iter_page_part_groups(
    parts: list[ParsedJianpuPart],
) -> Iterator[tuple[int, list[ParsedJianpuPart]]]:
    """把连续的 part 按 page_index 分组，产出 (page_index, group)。

    多页文档里每一页的声部都是独立编号的（`parse_jianpu_parts` 对每页每声部
    各产出一个 ParsedJianpuPart，各自从 1 开始），因此任何跨页的比较都没有意义。
    F1（小节数一致性）与 F3（连续小节号）共用这份分组语义。
    """
    index = 0
    while index < len(parts):
        page_index = parts[index].page_index
        end = index
        while end < len(parts) and parts[end].page_index == page_index:
            end += 1
        yield page_index, parts[index:end]
        index = end


def _part_source_token(text: str, part_index: int) -> _Token:
    """第 `part_index` 个 `@part` 标记对应的 token（parts 与标记同序）。"""
    markers = list(_PART_MARKER_RE.finditer(text))
    if part_index >= len(markers):
        return _Token(value="", line=1, column=1, start_utf16=0, end_utf16=0)
    match = markers[part_index]
    return _source_token(text, match.start(), match.end())


def _validate_part_ending_houses(
    text: str, parts: list[ParsedJianpuPart], tokens: list[_Token]
) -> None:
    for _page_index, group in _iter_page_part_groups(parts):
        measure_count = max((len(part.score.measures) for part in group), default=0)
        cells = [
            [
                part.score.measures[index] if index < len(part.score.measures) else None
                for part in group
            ]
            for index in range(measure_count)
        ]
        mismatch = find_house_number_mismatch(cells)
        if mismatch is None:
            continue
        anchor_part = next(
            (
                part
                for part in group
                if mismatch < len(part.score.measures)
                and any(
                    getattr(part.score.measures[mismatch], attribute) is not None
                    for attribute in (
                        "ending_start",
                        "ending_stop",
                        "ending_discontinue",
                    )
                )
            ),
            group[0],
        )
        display_measure = anchor_part.measure_number_base + mismatch
        token = next(
            (
                candidate
                for candidate in tokens
                if candidate.start_utf16 is not None
                and anchor_part.body_start_utf16
                <= candidate.start_utf16
                < anchor_part.body_end_utf16
                and candidate.measure == str(display_measure)
                and (
                    _ENDING_OPEN_PATTERN.fullmatch(candidate.value)
                    or candidate.value in _ENDING_CLOSE_TOKENS
                )
            ),
            None,
        ) or _part_source_token(text, anchor_part.part_index)
        token.measure = str(display_measure)
        raise JianpuSyntaxError(
            token, msg("diagnostic.endingMismatch", measure=display_measure)
        )


def _validate_part_measure_counts(text: str, parts: list[ParsedJianpuPart]) -> None:
    mismatch = find_measure_count_mismatch([part.score for part in parts])
    if mismatch is None:
        return
    page_index, description = mismatch
    anchor_part = next(
        (part for part in parts if part.page_index == page_index),
        parts[0],
    )
    token = _part_source_token(text, anchor_part.part_index)
    group = [part for part in parts if part.page_index == page_index]
    spans = [
        sum(measure.repeat_count for measure in part.score.measures) for part in group
    ]
    min_span = min(spans, default=0)
    max_span = max(spans, default=0)
    if group and min_span < max_span:
        # 同页各声部共用 base（_assign_measure_number_bases），第一个缺失
        # 小节的显示号 = base + 最短声部的 repeat 加权小节数。数量不同但
        # 占位相同（反复结构）时不存在缺失小节，保持 measure 为空。
        first_missing = group[0].measure_number_base + min_span
        token.measure = str(first_missing)
        shortest = "、".join(
            part.part_name or f"声部{part.part_index + 1}"
            for part, span in zip(group, spans, strict=True)
            if span == min_span
        )
        description = msg(
            description.key + "Missing",
            **description.params,
            part=shortest,
            first=first_missing,
        )
    raise JianpuSyntaxError(token, description)


def _validate_multi_rest_parts(
    text: str, parts: list[ParsedJianpuPart], *, recover: bool
) -> None:
    by_page: dict[int, list[ParsedJianpuPart]] = {}
    for part in parts:
        by_page.setdefault(part.page_index, []).append(part)
    for page in by_page.values():
        ranges = {
            (index, measure.multi_rest_count)
            for part in page
            for index, measure in enumerate(part.score.measures)
            if measure.multi_rest_count > 1
        }
        for index, count in sorted(ranges):
            heads = [
                part.score.measures[index] if index < len(part.score.measures) else None
                for part in page
            ]
            first = heads[0]
            if first is not None and all(
                head is not None
                and head.multi_rest_count == count
                and head.duration == first.duration
                for head in heads
            ):
                continue
            if recover:
                for head in heads:
                    if head is not None:
                        head.multi_rest_count = 1
                continue
            part = next(
                part
                for part, head in zip(page, heads, strict=True)
                if head is not None and head.multi_rest_count == count
            )
            token = _part_source_token(text, part.part_index)
            token.measure = str(index + part.measure_number_base)
            raise JianpuSyntaxError(token, msg("diagnostic.multiRestParts"))


def _stitch_cross_page_endings(parts: list[ParsedJianpuPart]) -> None:
    """把跨页续接的跳房子折回一栋。

    文本是逐页写的：房子跨页时，下一页开头必须再写一次 ``{N.}``，否则
    只看单页无法知道括号还在继续。解析因此把同一栋房子拆成两栋（谱面画
    两个 "1."，播放也可能重复）。这里按页内声部次序串起相邻页：上一页
    末小节还开着同号房子时，清掉下一页首小节的开房子标记，让跨度自然
    延伸到下一页的闭合点。

    解析多页文本时，页尾只有明确的闭合边界才会结束当前房子。
    """
    page_slots: dict[int, int] = {}
    chains: dict[int, list[ParsedJianpuPart]] = {}
    for part in parts:
        slot = page_slots.get(part.page_index, 0)
        page_slots[part.page_index] = slot + 1
        chains.setdefault(slot, []).append(part)
    for chain in chains.values():
        open_number: str | None = None
        previous_page = -2
        for part in chain:
            measures = part.score.measures
            if (
                open_number is not None
                and part.page_index == previous_page + 1
                and measures
                and measures[0].ending_start == open_number
            ):
                measures[0].ending_start = None
            else:
                open_number = None
            for measure in measures:
                open_number = (
                    measure.ending_start or measure.ending_resume or open_number
                )
                if (
                    measure.ending_stop is not None
                    or measure.ending_discontinue is not None
                ):
                    open_number = None
            previous_page = part.page_index
