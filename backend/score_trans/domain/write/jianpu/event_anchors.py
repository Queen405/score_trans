from __future__ import annotations
from dataclasses import dataclass
from .event_tokens import _TupletEmission
import re
from ....models.common.types import (
    AccidentalMode,
)
from ....models.score import Event
from .pitch_anchors import _append_pitch_anchors, _append_grace_anchors
from .anchor_ranges import AnchorRanges
from ...sources.provenance import slot_sources
from ...notation.performance_marks import mark_token
from .event_tokens import (
    _event_prefix_tokens,
    _event_to_token,
    _tuplet_emission_plan,
)


@dataclass(frozen=True, slots=True)
class AnchorLine:
    anchors: AnchorRanges
    line: str
    line_offset: int
    accidental_mode: AccidentalMode


def _collect_single_event(
    row: AnchorLine, event_cursor: int, event: Event, is_full_rest: bool
) -> int:
    line, accidental_mode = row.line, row.accidental_mode
    token = _event_to_token(
        event,
        accidental_mode=accidental_mode,
        full_measure_rest=is_full_rest,
    )
    prefixes = _event_prefix_tokens(event, accidental_mode)
    rendered = " ".join([*prefixes, token])
    position = line.find(rendered, event_cursor)
    if position < 0:
        return _advance_past_text_tokens(
            line,
            event_cursor,
            count=len(prefixes) + 1,
        )
    position += len(rendered) - len(token)
    _append_event_anchors(row, event, token, event_cursor, position)
    return position + len(token)


def _append_event_anchors(
    row: AnchorLine, event: Event, token: str, segment_start: int, token_start: int
) -> None:
    anchors, line, accidental_mode = row.anchors, row.line, row.accidental_mode
    absolute_start = row.line_offset + token_start
    _append_pitch_anchors(anchors, event, token, absolute_start, accidental_mode)
    _event_links(anchors, event, token, absolute_start)
    if event.dotted:
        offsets = [i for i, value in enumerate(token) if value == "."]
        for index, offset in enumerate(offsets[-event.dotted :]):
            sources = slot_sources(
                event, "augmentation_dot", f"augmentation_dot:{index}", index
            )
            for source in sources:
                start = absolute_start + offset
                anchors.add(source, start, start + 1, "augmentation_dot")

    # 连音组内的力度和奏法记号也要参与来源定位。
    prefix = line[segment_start : token_start + len(token)]
    prefix_base = absolute_start - (token_start - segment_start)
    _append_grace_anchors(anchors, event, prefix, prefix_base, accidental_mode)
    _append_prefix_role_anchors(
        anchors,
        event,
        prefix,
        prefix_base,
    )


def _append_dynamic(
    anchors: AnchorRanges, event: Event, prefix: str, absolute_start: int
) -> int:
    if not event.dynamic:
        return 0
    token = rf"\{event.dynamic}"
    offset = prefix.find(token)
    if offset < 0:
        return 0
    start = absolute_start + offset
    for source in event.source_roles.get("dynamic", []):
        anchors.add(source, start, start + len(token), "dynamic")
    return offset + len(token)


def _append_prefix_role_anchors(
    anchors: AnchorRanges,
    event: Event,
    prefix: str,
    absolute_start: int,
) -> None:
    search_from = _append_dynamic(anchors, event, prefix, absolute_start)
    role_marks = (
        ("articulation", list(event.articulations)),
        ("ornament", list(event.ornaments)),
        ("technical", list(event.technical)),
    )
    for role, marks in role_marks:
        for ordinal, mark in enumerate(marks):
            sources = slot_sources(event, role, mark, ordinal)
            # MusicXML stores trills under ornaments, the editor groups them with articulations.
            if mark == "trill-mark" and not sources:
                sources = slot_sources(event, "ornament", mark, 0)
            mark_text = mark_token(mark)
            if not mark_text:
                continue
            rendered = f"^{mark_text}"
            offset = prefix.find(rendered, search_from)
            if offset < 0:
                offset = prefix.find(rendered)
            if offset < 0:
                continue
            start = absolute_start + offset
            for source in sources:
                anchors.add(source, start, start + len(rendered), role)
            search_from = offset + len(rendered)


def _advance_past_text_tokens(line: str, cursor: int, *, count: int = 1) -> int:
    current = cursor
    for _index in range(max(1, count)):
        match = re.search(r"\S+", line[current:])
        if match is None:
            return len(line)
        current += match.end()
    return current


def _append_tuplet_anchors(
    anchors: AnchorRanges,
    group: list[Event],
    opening: int,
) -> None:
    for member in group:
        for source in member.source_roles.get("tuplet", []):
            anchors.add(source, opening, opening + 1, "tuplet")


def _event_links(
    anchors: AnchorRanges, event: Event, token: str, absolute_start: int
) -> None:
    for enabled, offset, role, source_role in (
        (event.slur_start, token.find("("), "slur", "slur_start"),
        (event.slur_stop, token.rfind(")"), "slur", "slur_stop"),
        (event.tie_start, token.rfind("~"), "tie", "tie_start"),
        (event.tie_stop, token.find("~"), "tie", "tie_stop"),
    ):
        if not enabled or offset < 0:
            continue
        sources = event.source_roles.get(source_role, [])
        if role == "tie" and not sources:
            sources = event.source_roles.get(source_role.replace("tie", "slur"), [])
        for source_id in sources:
            start = absolute_start + offset
            anchors.add(source_id, start, start + 1, role)


def _tuplet_slurs(
    row: AnchorLine,
    group: list[Event],
    plan: _TupletEmission,
    slur_start: int,
    slur_end: int,
) -> None:
    line, anchors, line_offset = row.line, row.anchors, row.line_offset
    group_close = slur_end - 1
    endpoints = (
        (plan.external_start, slur_start, "(", "slur_start"),
        (plan.external_stop, slur_end, ")", "slur_stop"),
    )
    for member, offset, symbol, role in endpoints:
        if member is None or not 0 <= offset < len(line) or line[offset] != symbol:
            continue
        if role == "slur_stop" and group_close < 0:
            continue
        start = line_offset + offset
        for source in group[member].source_roles.get(role, []):
            anchors.add(source, start, start + 1, "slur")


def _member_anchors(
    row: AnchorLine,
    group: list[Event],
    plan: _TupletEmission,
    event_cursor: int,
    group_close: int,
) -> int:
    line = row.line
    for group_event, token in zip(group, plan.bodies):
        position = line.find(
            token,
            event_cursor,
            group_close if group_close >= 0 else len(line),
        )
        if position < 0:
            if group_close < 0:
                event_cursor = _advance_past_text_tokens(line, event_cursor)
            continue
        _append_event_anchors(row, group_event, token, event_cursor, position)
        event_cursor = position + len(token)
    return event_cursor


def _group_anchors(row: AnchorLine, group: list[Event], event_cursor: int) -> int:
    line, anchors, line_offset, accidental_mode = (
        row.line,
        row.anchors,
        row.line_offset,
        row.accidental_mode,
    )
    plan = _tuplet_emission_plan(group, accidental_mode=accidental_mode)
    group_open = line.find("$", event_cursor)
    group_close = line.find("$", group_open + 1) if group_open >= 0 else -1
    if group_close >= 0:
        event_cursor = group_open + 1
        _append_tuplet_anchors(anchors, group, line_offset + group_open)
    slur_start = group_open - len(plan.length_prefix) - 1
    slur_end = group_close + 1
    event_cursor = _member_anchors(row, group, plan, event_cursor, group_close)
    _tuplet_slurs(row, group, plan, slur_start, slur_end)
    if group_close >= 0:
        event_cursor = slur_end + int(plan.external_stop is not None)
    return event_cursor
