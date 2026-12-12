"""将源页、分谱与分页后的小节编号对应起来。"""

from __future__ import annotations

from dataclasses import dataclass

from ...models.render.schemas import (
    BatchRenderPageRequest,
    RenderPageMeasureRange,
)
from ...models.score import JianpuScore
from ...services.render import A4MeasureRange


@dataclass(slots=True)
class _SourcePageRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


def _join_batch_parts(
    page_scores_list: list[list[JianpuScore]],
    initial_measure_number: int,
) -> list[JianpuScore]:
    current_measure = initial_measure_number
    for page_scores in page_scores_list:
        max_measure_count = 0
        for score in page_scores:
            count = sum(getattr(m, "repeat_count", 1) for m in score.measures)
            max_measure_count = max(max_measure_count, count)
        for score in page_scores:
            _renumber_score(score, current_measure)
        current_measure += max_measure_count

    # Each request page is parsed independently, with local page indexes.
    # Give those segments distinct indexes so score_parts joins matching
    # staves across pages instead of treating them as additional staves.
    page_offset = 0
    for page_scores in page_scores_list:
        local_pages = sorted({score.page_index for score in page_scores})
        page_indexes = {
            local: page_offset + index for index, local in enumerate(local_pages)
        }
        for score in page_scores:
            score.page_index = page_indexes[score.page_index]
        page_offset += len(local_pages)

    return [score for page_scores in page_scores_list for score in page_scores]


def _tag_score_source_page(score: JianpuScore, source_page_index: int) -> None:
    prefix = f"p{source_page_index}|"
    for measure in score.measures:
        measure.source_page_index = source_page_index
        for event in measure.events:
            event.source_ids = [
                source_id if source_id.startswith(prefix) else f"{prefix}{source_id}"
                for source_id in event.source_ids
            ]
            event.source_roles = {
                role: [
                    source_id
                    if source_id.startswith(prefix)
                    else f"{prefix}{source_id}"
                    for source_id in source_ids
                ]
                for role, source_ids in event.source_roles.items()
            }


def _request_source_page_index(
    page: BatchRenderPageRequest,
    fallback: int,
) -> int:
    if page.source_page_index is None:
        return fallback
    return page.source_page_index


def _source_page_for_index(
    pages: list[BatchRenderPageRequest],
    source_page_index: int,
) -> BatchRenderPageRequest | None:
    for index, page in enumerate(pages):
        if _request_source_page_index(page, index) == source_page_index:
            return page
    return None


def _source_ranges_for_scores(scores: list[JianpuScore]) -> list[_SourcePageRange]:
    ranges: list[_SourcePageRange] = []
    for index, score in enumerate(scores):
        starts: list[int] = []
        ends: list[int] = []
        for measure in score.measures:
            start = _measure_number_as_int(measure.display_number)
            if start is None:
                continue
            repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
            starts.append(start)
            ends.append(start + repeat_count - 1)
        ranges.append(
            _SourcePageRange(
                source_page_index=(
                    next(
                        (
                            measure.source_page_index
                            for measure in score.measures
                            if measure.source_page_index is not None
                        ),
                        index,
                    )
                ),
                start_measure_number=min(starts) if starts else None,
                end_measure_number=max(ends) if ends else None,
            )
        )
    return ranges


def _page_measure_ranges(
    page_ranges: list[A4MeasureRange],
    source_ranges: list[_SourcePageRange],
) -> list[RenderPageMeasureRange]:
    page_start, page_end = _measure_bounds(page_ranges)
    if page_start is None or page_end is None or not source_ranges:
        return [
            RenderPageMeasureRange(
                source_page_index=item.source_page_index,
                start_measure_number=item.start_measure_number,
                end_measure_number=item.end_measure_number,
            )
            for item in page_ranges
        ]
    ranges: list[RenderPageMeasureRange] = []
    for item in source_ranges:
        if item.start_measure_number is None or item.end_measure_number is None:
            continue
        start = max(page_start, item.start_measure_number)
        end = min(page_end, item.end_measure_number)
        if start <= end:
            ranges.append(
                RenderPageMeasureRange(
                    source_page_index=item.source_page_index,
                    start_measure_number=start,
                    end_measure_number=end,
                )
            )
    return ranges or [
        RenderPageMeasureRange(
            source_page_index=item.source_page_index,
            start_measure_number=item.start_measure_number,
            end_measure_number=item.end_measure_number,
        )
        for item in page_ranges
    ]


def _measure_bounds(
    ranges: list[A4MeasureRange],
) -> tuple[int | None, int | None]:
    starts = [
        item.start_measure_number
        for item in ranges
        if item.start_measure_number is not None
    ]
    ends = [
        item.end_measure_number
        for item in ranges
        if item.end_measure_number is not None
    ]
    if not starts or not ends:
        return None, None
    return min(starts), max(ends)


def _measure_number_as_int(value: object) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def _renumber_score(score: JianpuScore, start: int) -> None:
    current = start
    for measure in score.measures:
        measure.display_number = current
        for block in measure.text_blocks:
            if block.role == "measure_number":
                block.text = str(current)
                block.measure_number = current
        current += getattr(measure, "repeat_count", 1)


def _renumber_scores_continuously(
    scores: list[JianpuScore],
    *,
    initial_measure_number: int | None = None,
) -> None:
    current: int | None = initial_measure_number
    for score in scores:
        if current is None:
            current = _first_measure_number(score) or 1
        _renumber_score(score, current)
        current += sum(
            getattr(measure, "repeat_count", 1) for measure in score.measures
        )


def _first_measure_number(score: JianpuScore) -> int | None:
    for measure in score.measures:
        raw = str(measure.display_number).strip()
        if raw.isdigit():
            return int(raw)
    return None
