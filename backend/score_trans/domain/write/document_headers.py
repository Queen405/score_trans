from __future__ import annotations
import json
from ...models.score import JianpuScore
from ..score.voices import (
    is_grand_staff_name,
    split_staff_name,
)


def _part_name(
    score: JianpuScore,
    source_staves: dict[tuple[int, str], set[str]],
    source_parts_by_name: dict[tuple[int, str], set[str]],
) -> str:
    name, existing_staff = split_staff_name(score.part_name)
    staff = score.part_staff
    if existing_staff:
        name = score.part_name
    elif (
        staff
        and staff.isdigit()
        and (
            not score.musicxml_part_id
            or len(source_staves.get((score.page_index, score.musicxml_part_id), ()))
            > 1
        )
    ):
        name = f"{name} (staff {staff})"
    elif (
        len(
            source_parts_by_name.get(
                (score.page_index, " ".join(name.casefold().split())), ()
            )
        )
        > 1
    ):
        # Keep two separately imported same-named performers distinguishable.
        name = f"{name} (staff 1)"
    return name


def _staff_names(
    scores: list[JianpuScore],
) -> tuple[dict[tuple[int, str], set[str]], dict[tuple[int, str], set[str]]]:
    source_staves: dict[tuple[int, str], set[str]] = {}
    source_parts_by_name: dict[tuple[int, str], set[str]] = {}
    for score in scores:
        if score.musicxml_part_id and score.part_staff:
            source_staves.setdefault(
                (score.page_index, score.musicxml_part_id), set()
            ).add(score.part_staff)
        if score.musicxml_part_id and is_grand_staff_name(score.part_name):
            name, _ = split_staff_name(score.part_name)
            source_parts_by_name.setdefault(
                (score.page_index, " ".join(name.casefold().split())), set()
            ).add(score.musicxml_part_id)

    return source_staves, source_parts_by_name


def _empty_page_header(first: JianpuScore, index: int) -> str:
    names = first.source_page_names
    return _page_header(index, names[index] if index < len(names) else "")


def _page_header(index: int, name: str) -> str:
    suffix = f" name={json.dumps(name, ensure_ascii=False)}" if name else ""
    return f"// @page {index + 1}{suffix}"


def _has_pages(scores: list[JianpuScore]) -> bool:
    return scores[0].page_count > 1 or any(s.page_input_file_name for s in scores)
