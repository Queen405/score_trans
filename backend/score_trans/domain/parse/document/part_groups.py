"""全曲按逻辑声部解析组号，每页保持原有分谱顺序。"""

from __future__ import annotations

from graphlib import CycleError
from re import Match

from ....models.common.messages import msg
from ...score.part_alignment import (
    MemberOrderError,
    TrackKey,
    ordered_tracks,
    score_page_keys,
)
from ..notation_types import JianpuSyntaxError, ParsedJianpuPart, _source_token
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


def read_part_group(part: ParsedJianpuPart, marker: Match[str], recover: bool) -> None:
    raw = marker.group("group")
    if raw is None:
        return
    if raw.isascii() and raw.isdecimal() and len(raw) <= 4300:
        part.score.part_group = int(raw)
    else:
        _report(marker, part, "diagnostic.groupNumber", recover)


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


def _inherit_voice_names(pages: list[list[ParsedJianpuPart]]) -> None:
    """完整页的 @part 编号逐页从 1 开始。存在换位或换乐器的证据时不按序推断。"""
    width = max(map(len, pages), default=0)
    complete = [page for page in pages if len(page) == width]
    if len(complete) < 2:
        return
    columns = list(zip(*complete, strict=True))
    names = [_column_names(column) for column in columns]
    for column, known in zip(columns, names, strict=True):
        if len(known) != 1:
            continue
        identity, name = next(iter(known.items()))
        slots = [i for i, choices in enumerate(names) if identity in choices]
        # 多个编号共用同名时，必须有一页同时列出这些成员，避免将换位当成重奏。
        if not any(
            all(_identity(page[i]) == identity for i in slots) for page in complete
        ):
            continue
        _name_column(column, identity, name)


def _identity(part: ParsedJianpuPart) -> tuple[str, str | None]:
    return " ".join(part.score.part_name.casefold().split()), part.score.part_staff


def _column_names(
    column: tuple[ParsedJianpuPart, ...],
) -> dict[tuple[str, str | None], str]:
    names = {}
    for part in column:
        key = _identity(part)
        if key[0] and key[0] != "voice":
            names.setdefault(key, part.score.part_name)
    return names


def resolve_part_groups(
    parts: list[ParsedJianpuPart], markers: list[Match[str]], recover: bool
) -> None:
    pages = [row for _, row in _iter_page_part_groups(parts)]
    _inherit_voice_names(pages)
    if not any(marker.group("group") is not None for marker in markers):
        return
    locations = _read_groups(parts, markers, recover)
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


def _name_column(
    column: tuple[ParsedJianpuPart, ...], identity: tuple[str, str | None], name: str
) -> None:
    for part in column:
        if _identity(part) == ("voice", identity[1]):
            part.score.part_name = name


def _read_groups(
    parts: list[ParsedJianpuPart], markers: list[Match[str]], recover: bool
) -> dict[int, Match[str]]:
    locations = {}
    for part, marker in zip(parts, markers, strict=True):
        read_part_group(part, marker, recover)
        locations[part.part_index] = marker
    return locations
