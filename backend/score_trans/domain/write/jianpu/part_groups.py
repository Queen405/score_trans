"""Write each logical track's group once, using MusicXML identities when available."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from graphlib import CycleError
from itertools import groupby

from ....models.score import JianpuScore
from ...score.part_alignment import TrackKey, ordered_tracks, score_page_keys


def _inferred_groups(tracks: dict[TrackKey, JianpuScore]) -> dict[TrackKey, int]:
    counts = Counter((s.musicxml_part_id, s.part_name) for s in tracks.values())
    names: dict[str, set[str]] = defaultdict(set)
    for score in tracks.values():
        if score.musicxml_part_id:
            names[score.part_name].add(score.musicxml_part_id)
    groups = {}
    previous = None
    group = 0
    for key, score in tracks.items():
        ident = score.musicxml_part_id
        if not ident or (
            counts[ident, score.part_name] == 1 and len(names[score.part_name]) == 1
        ):
            previous = None
            continue
        if (ident, score.part_name) != previous:
            group += 1
        previous = (ident, score.part_name)
        groups[key] = group
    return groups


def group_suffixes(scores: list[JianpuScore]) -> list[str]:
    pages = [list(g) for _, g in groupby(scores, key=lambda s: s.page_index)]
    return page_suffixes(pages)


def _next_declared(
    keys: list[TrackKey], declared: dict[TrackKey, int]
) -> dict[TrackKey, int | None]:
    limit = None
    ceilings = {}
    for key in reversed(keys):
        if declared.get(key):
            limit = declared[key]
        ceilings[key] = limit
    return ceilings


def _number_groups(
    tracks: dict[TrackKey, JianpuScore], declared: dict[TrackKey, int]
) -> dict[TrackKey, int]:
    """只在手动组之间可用的编号区间内分配自动组，不改用户编号。"""
    inferred = _inferred_groups(tracks)
    result = declared.copy()
    keys = list(tracks)
    ceilings = _next_declared(keys, declared)
    last = 0
    previous = None
    for key in keys:
        if key in declared:
            last = declared[key] or last
            previous = None
            continue
        current = inferred.get(key)
        if current and (
            current == previous or ceilings[key] is None or last + 1 < ceilings[key]
        ):
            if current != previous:
                last += 1
            result[key] = last
            previous = current
        else:
            previous = None
    return result


def page_suffixes(pages: list[list[JianpuScore]]) -> list[str]:
    keys = score_page_keys(pages)
    tracks: dict[TrackKey, JianpuScore] = {}
    declared: dict[TrackKey, int] = {}
    for page, row in sorted(
        zip(pages, keys, strict=True), key=lambda pair: -len(pair[0])
    ):
        for score, key in zip(page, row, strict=True):
            tracks.setdefault(key, score)
            if score.part_group is not None:
                declared[key] = score.part_group
    try:
        order = ordered_tracks(keys, declared, infer=True)
    except CycleError:
        # 各页顺序互相矛盾时无法推断递增编号，仍保留原始声明供校验定位。
        groups = declared
    else:
        groups = _number_groups({k: tracks[k] for k in order}, declared)
    return _group_markers(pages, keys, groups)


def _group_markers(
    pages: list[list[JianpuScore]],
    keys: list[list[TrackKey]],
    groups: dict[TrackKey, int],
) -> list[str]:
    # 只剩第二架同名钢琴时不能省略用来消歧的组号。
    unmarked = (
        score_page_keys(
            [
                [
                    replace(s, part_group=None, musicxml_part_id="", clef_sign="")
                    for s in page
                ]
                for page in pages
            ]
        )
        if groups
        else keys
    )
    return _first_or_ambiguous(keys, unmarked, groups)


def _first_or_ambiguous(
    keys: list[list[TrackKey]],
    unmarked: list[list[TrackKey]],
    groups: dict[TrackKey, int],
) -> list[str]:
    # 对齐先处理声部最完整的页。该页必须保留消歧所需的声明，
    # 即使同一组在更早的缺席页恰好占据了默认位置。
    ambiguous = {
        key[0]
        for row, implicit in zip(keys, unmarked, strict=True)
        for key, default in zip(row, implicit, strict=True)
        if key != default
    }
    suffixes = []
    emitted = set()
    for row in keys:
        for key in row:
            emit = key in groups and (key not in emitted or key[0] in ambiguous)
            suffixes.append(f" group={groups[key]}" if emit else "")
            emitted.add(key)
    return suffixes
