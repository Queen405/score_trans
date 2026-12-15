"""按实际写出的记号顺序建立字符区间和原谱对象之间的映射。"""

from __future__ import annotations
from ..range_marks import mask_commands, written_event

import re

from ...models.common.types import (
    AccidentalMode,
    PolyphonyMode,
)
from ...models.provenance.schemas import TextAnchor
from ...models.score import Event, JianpuScore, Measure
from ..accidentals import pitch_to_token
from ..jianpu_tokens import (
    duration_prefix,
    leading_decoration_length,
)
from ..provenance import slot_sources
from ..performance_marks import event_mark_ids, mark_token
from .emission_lanes import (
    _measure_event_groups,
    written_measures,
)
from .event_tokens import (
    _collect_tuplet_events,
    _event_to_token,
    _full_measure_rest,
    _grace_mark_tokens,
    _is_complete_tuplet,
    _tuplet_emission_plan,
)


def _text_anchors(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    anchors = _text_anchors_raw(score, text, accidental_mode, polyphony_mode)
    for anchor in anchors:
        anchor.start_utf16 = _utf16_offset(text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(text, anchor.end_utf16)
    anchors.sort(key=lambda anchor: (anchor.start_utf16, anchor.end_utf16))
    return anchors


def _text_anchors_raw(
    score: JianpuScore,
    text: str,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    if not score.measures:
        return []

    lines = text.splitlines(keepends=True)
    lyric_line_count = sum(1 for line in lines if "/L:" in line)

    measures = list(written_measures(score))
    tempo_line_count = sum(item.tempo_line is not None for item in measures)
    first_measure_line = (
        len(lines) - len(measures) - tempo_line_count - lyric_line_count
    )
    if first_measure_line < 0:
        return []

    anchors: list[TextAnchor] = []
    seen: set[tuple[str, int, int, str]] = set()
    line_offset = sum(len(line) for line in lines[:first_measure_line])

    line_index = first_measure_line
    for item in measures:
        measure_index, measure = item.index, item.measure
        if item.tempo_line is not None:
            line_offset += len(lines[line_index])
            line_index += 1
        line = lines[line_index].rstrip("\r\n")

        event_cursor = item.body_offset
        if measure.multi_rest_count > 1:
            positions = [match.start() for match in re.finditer(r"\bw0\b", line)]
            for rest in score.measures[
                measure_index : measure_index + measure.multi_rest_count
            ]:
                for lane, event in enumerate(rest.events):
                    position = positions[min(lane, len(positions) - 1)]
                    _append_event_anchors(
                        anchors,
                        seen,
                        event,
                        "w0",
                        line_offset + position,
                        line,
                        position,
                        position,
                        accidental_mode,
                    )
            line_offset += len(lines[line_index])
            line_index += 1
            continue
        event_groups = _measure_event_groups(
            score.measures,
            measure_index,
            polyphony_mode,
            has_leading_declaration=bool(item.lead_tokens or item.tempo_line),
        )
        line = mask_commands(line, measure, anchors, line_offset)
        for lane_index, events in enumerate(event_groups):
            if lane_index:
                event_cursor = max(event_cursor, line.find("&", event_cursor) + 1)
            events = [written_event(event) for event in events]
            event_cursor = _collect_measure_line_anchors(
                anchors,
                seen,
                line,
                line_offset,
                event_cursor,
                events,
                measure,
                accidental_mode=accidental_mode,
            )
        line_offset += len(lines[line_index])
        line_index += 1
    return anchors


def _collect_measure_line_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    line: str,
    line_offset: int,
    event_cursor: int,
    events: list[Event],
    measure: Measure,
    *,
    accidental_mode: AccidentalMode,
) -> int:
    index = 0
    full_rest = _full_measure_rest(events, measure)
    while index < len(events):
        event = events[index]
        if (
            event is not full_rest
            and event.kind == "rest"
            and event.hidden
            and event.tuplet_id is None
        ):
            index += 1
            continue
        group = (
            _collect_tuplet_events(events, index)
            if event.tuplet_start and event.tuplet_count
            else []
        )
        if _is_complete_tuplet(group):
            plan = _tuplet_emission_plan(group, accidental_mode=accidental_mode)
            group_open = line.find("$", event_cursor)
            group_close = line.find("$", group_open + 1) if group_open >= 0 else -1
            if group_close >= 0:
                event_cursor = group_open + 1
                _append_tuplet_anchors(anchors, seen, group, line_offset + group_open)
            slur_start = group_open - len(plan.length_prefix) - 1
            slur_end = group_close + 1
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
                _append_event_anchors(
                    anchors,
                    seen,
                    group_event,
                    token,
                    line_offset + position,
                    line,
                    event_cursor,
                    position,
                    accidental_mode,
                )
                event_cursor = position + len(token)
            endpoints = (
                (plan.external_start, slur_start, "(", "slur_start"),
                (plan.external_stop, slur_end, ")", "slur_stop"),
            )
            for member, offset, symbol, role in endpoints:
                if (
                    member is None
                    or not 0 <= offset < len(line)
                    or line[offset] != symbol
                ):
                    continue
                if role == "slur_stop" and group_close < 0:
                    continue
                start = line_offset + offset
                for source in group[member].source_roles.get(role, []):
                    _append_anchor(anchors, seen, source, start, start + 1, "slur")
            if group_close >= 0:
                event_cursor = slur_end + int(plan.external_stop is not None)
            index += len(group)
            continue

        token = _event_to_token(
            event,
            accidental_mode=accidental_mode,
            full_measure_rest=event is full_rest,
        )
        position = line.find(token, event_cursor)
        if position < 0:
            event_cursor = _advance_past_text_tokens(
                line,
                event_cursor,
                count=_rendered_event_token_count(event),
            )
            index += 1
            continue
        _append_event_anchors(
            anchors,
            seen,
            event,
            token,
            line_offset + position,
            line,
            event_cursor,
            position,
            accidental_mode,
        )
        event_cursor = position + len(token)
        index += 1
    return event_cursor


def _pitch_body_start(event: Event, token: str, accidental_mode: AccidentalMode) -> int:
    group_open = token.find("$")
    if group_open < 0:
        grace_prefix = " ".join(_grace_mark_tokens(event, accidental_mode))
        body_start = (
            len(grace_prefix) + 1
            if grace_prefix and token.startswith(grace_prefix + " ")
            else 0
        )
        body_start += leading_decoration_length(token[body_start:])
    else:
        body_start = group_open + 1
    body_start += len(duration_prefix(token[body_start:]))
    return body_start


def _append_pitch_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    token: str,
    absolute_start: int,
    accidental_mode: AccidentalMode,
) -> None:
    body_start = _pitch_body_start(event, token, accidental_mode)
    if event.kind == "rest":
        body_offset = token.find("0", body_start)
        for source_id in event.source_roles.get(
            "rest", event.source_roles.get("note", [])
        ):
            _append_anchor(
                anchors,
                seen,
                source_id,
                absolute_start + body_offset,
                absolute_start + body_offset + 1,
                "rest",
            )
    else:
        pitch_cursor = body_start
        for ordinal, pitch in enumerate(event.pitches):
            pitch_token = pitch_to_token(pitch, accidental_mode=accidental_mode)
            pitch_offset = token.find(pitch_token, pitch_cursor)
            if pitch_offset < 0:
                continue
            degree_match = re.search(r"[1-7]", pitch_token)
            if not degree_match:
                continue
            start = absolute_start + pitch_offset + degree_match.start()
            notes = (
                [pitch.source_id]
                if pitch.source_id
                else slot_sources(event, "note", f"note:{pitch.token_index}", ordinal)
            )
            for source in notes:
                _append_anchor(anchors, seen, source, start, start + 1, "note")
            accidentals = (
                [pitch.accidental_source_id]
                if pitch.accidental_source_id
                else []
                if any(p.accidental_source_id for p in event.pitches)
                else slot_sources(
                    event, "accidental", f"accidental:{pitch.token_index}", ordinal
                )
            )
            # 隐含变音仍用音级数字定位。
            left, right = _accidental_span(pitch_token) or degree_match.span()
            base = absolute_start + pitch_offset
            for source in accidentals:
                _append_anchor(
                    anchors, seen, source, base + left, base + right, "accidental"
                )
            pitch_cursor = pitch_offset + len(pitch_token)


def _append_event_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    token: str,
    absolute_start: int,
    line: str,
    segment_start: int,
    token_start: int,
    accidental_mode: AccidentalMode,
) -> None:

    _append_pitch_anchors(anchors, seen, event, token, absolute_start, accidental_mode)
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
            _append_anchor(anchors, seen, source_id, start, start + 1, role)
    if event.dotted:
        offsets = [i for i, value in enumerate(token) if value == "."]
        for index, offset in enumerate(offsets[-event.dotted :]):
            sources = slot_sources(
                event, "augmentation_dot", f"augmentation_dot:{index}", index
            )
            for source in sources:
                start = absolute_start + offset
                _append_anchor(
                    anchors, seen, source, start, start + 1, "augmentation_dot"
                )

    # 连音组内的力度和奏法记号也要参与来源定位。
    prefix = line[segment_start : token_start + len(token)]
    prefix_base = absolute_start - (token_start - segment_start)
    _append_grace_anchors(anchors, seen, event, prefix, prefix_base, accidental_mode)
    _append_prefix_role_anchors(
        anchors,
        seen,
        event,
        prefix,
        prefix_base,
    )


def _append_grace_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    prefix: str,
    base: int,
    mode: AccidentalMode,
) -> None:
    for sign, pitches in (("^q{", event.grace_before), ("^h{", event.grace_after)):
        offset = prefix.find(sign)
        if not pitches or offset < 0:
            continue
        offset += len(sign)
        for pitch in pitches:
            token = pitch_to_token(pitch, accidental_mode=mode)
            if not prefix.startswith(token, offset):
                break
            start = base + offset
            if pitch.source_id:
                _append_anchor(
                    anchors, seen, pitch.source_id, start, start + len(token), "note"
                )
            if pitch.accidental_source_id:
                left, right = _accidental_span(token) or (0, len(token))
                _append_anchor(
                    anchors,
                    seen,
                    pitch.accidental_source_id,
                    start + left,
                    start + right,
                    "accidental",
                )
            offset += len(token) + 1


def _append_prefix_role_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    prefix: str,
    absolute_start: int,
) -> None:
    search_from = 0
    if event.dynamic:
        dynamic_token = f"\\{event.dynamic}"
        offset = prefix.find(dynamic_token, search_from)
        if offset >= 0:
            for source_id in event.source_roles.get("dynamic", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + len(dynamic_token),
                    "dynamic",
                )
            search_from = offset + len(dynamic_token)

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
                _append_anchor(
                    anchors, seen, source, start, start + len(rendered), role
                )
            search_from = offset + len(rendered)


def _accidental_span(token: str) -> tuple[int, int] | None:
    degree = re.search(r"[1-7]", token)
    if degree is None:
        return None
    if degree.start() > 0:
        return (0, degree.start())
    suffix = re.search(r"(?:bb|x|#|b)$", token)
    if suffix:
        return suffix.span()
    return None


def _advance_past_text_tokens(line: str, cursor: int, *, count: int = 1) -> int:
    current = cursor
    for _index in range(max(1, count)):
        match = re.search(r"\S+", line[current:])
        if match is None:
            return len(line)
        current += match.end()
    return current


def _rendered_event_token_count(event: Event) -> int:
    count = 1
    if event.dynamic:
        count += 1
    all_marks = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    count += sum(
        1
        for mark in event_mark_ids(
            all_marks,
            list(event.ornaments),
            list(event.technical),
        )
        if mark_token(mark)
    )
    if event.slide_stop:
        count += 1
    return count


def _append_tuplet_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    group: list[Event],
    opening: int,
) -> None:
    for member in group:
        for source in member.source_roles.get("tuplet", []):
            _append_anchor(anchors, seen, source, opening, opening + 1, "tuplet")


def _append_anchor(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    source_id: str,
    start: int,
    end: int,
    role: str,
) -> None:
    if start < 0 or end <= start:
        return
    key = (source_id, start, end, role)
    if key in seen:
        return
    seen.add(key)
    anchors.append(
        TextAnchor(
            source_id=source_id,
            start_utf16=start,
            end_utf16=end,
            role=role,
        )
    )


def _utf16_offset(text: str, offset: int) -> int:
    return len(text[:offset].encode("utf-16-le")) // 2
