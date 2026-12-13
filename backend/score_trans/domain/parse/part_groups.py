"""全曲按逻辑声部解析组号，每页保持原有分谱顺序。"""

from __future__ import annotations

from graphlib import CycleError
from re import Match

from ...models.common.messages import msg
from ..part_alignment import MemberOrderError, TrackKey, ordered_tracks, score_page_keys
from .notation_types import JianpuSyntaxError, ParsedJianpuPart, _source_token
from .part_checks import _iter_page_part_groups


def _report(
    marker: Match[str], part: ParsedJianpuPart, key: str, recover: bool
) -> None:
    start, end = marker.span("group") if marker.group("group") else marker.span()
    error = JianpuSyntaxError(_source_token(marker.string, start, end), msg(key))
    error.source_page = part.source_page
    if not recover:
        raise error
    part.group_error = error.diagnostic()
    if part.score.measures:
        part.score.measures[0].syntax_error = error.detail


def _bad_order(groups: list[int | None]) -> int | None:
    last = 0
    for i, value in enumerate(groups):
        if not value:
            continue
        if value < last or (value == last and groups[i - 1] != value):
            return i
        last = value
    return None


def _read_groups(
    parts: list[ParsedJianpuPart], markers: list[Match[str]], recover: bool
) -> dict[int, Match[str]]:
    locations = {}
    for part, marker in zip(parts, markers, strict=True):
        locations[part.part_index] = marker
        raw = marker.group("group")
        if raw is None:
            continue
        if raw.isascii() and raw.isdecimal() and len(raw) <= 4300:
            part.score.part_group = int(raw)
        else:
            _report(marker, part, "diagnostic.groupNumber", recover)
    return locations


def _inherited_groups(
    parts: list[ParsedJianpuPart],
    markers: dict[int, Match[str]],
    keys: list[list[TrackKey]],
    recover: bool,
) -> dict[TrackKey, int]:
    declared: dict[TrackKey, int] = {}
    indexed = list(zip(parts, (k for row in keys for k in row), strict=True))
    for part, key in indexed:
        value = part.score.part_group
        if value is not None and declared.setdefault(key, value) != value:
            _report(
                markers[part.part_index],
                part,
                "diagnostic.groupConflict",
                recover,
            )
    for part, key in indexed:
        part.score.part_group = declared.get(key)
    return declared


def resolve_part_groups(
    parts: list[ParsedJianpuPart], markers: list[Match[str]], recover: bool
) -> None:
    if not any(marker.group("group") is not None for marker in markers):
        return
    locations = _read_groups(parts, markers, recover)
    pages = [row for _, row in _iter_page_part_groups(parts)]
    keys = score_page_keys([[part.score for part in page] for page in pages])
    declared = _inherited_groups(parts, locations, keys, recover)
    for page in pages:
        bad = _bad_order([part.score.part_group for part in page])
        if bad is not None:
            part = page[bad]
            _report(locations[part.part_index], part, "diagnostic.groupOrder", recover)
            return
    conflict = _order_conflict(parts, keys, declared)
    if conflict:
        location, reason = conflict
        _report(locations[location.part_index], location, reason, recover)


def _order_conflict(
    parts: list[ParsedJianpuPart],
    keys: list[list[TrackKey]],
    declared: dict[TrackKey, int],
) -> tuple[ParsedJianpuPart, str] | None:
    try:
        ordered_tracks(keys, declared)
    except CycleError as error:
        key = (
            "diagnostic.groupTrackOrder"
            if isinstance(error, MemberOrderError)
            else "diagnostic.groupOrder"
        )
        involved = set(error.args[1])
        pairs = zip(parts, (k for row in keys for k in row), strict=True)
        part = next(
            (
                p
                for p, k in reversed(list(pairs))
                if k in involved or p.score.part_group in involved
            ),
            parts[-1],
        )
        return part, key
    return None
