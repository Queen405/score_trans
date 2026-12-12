"""按实际写出的记号顺序建立字符区间和原谱对象之间的映射。"""

from __future__ import annotations

import re

from ...models.common.types import (
    AccidentalMode,
    PolyphonyMode,
)
from ...models.provenance.schemas import TextAnchor
from ...models.score import DEFAULT_TEMPO, Event, JianpuScore, Measure
from ..accidentals import pitch_to_token
from ..jianpu_tokens import (
    duration_prefix,
    leading_decoration_length,
)
from ..performance_marks import event_mark_ids, mark_token
from .emission_lanes import (
    _lead_skip_length,
    _measure_event_groups,
    _measure_lead_info,
    _written_measures,
)
from .event_tokens import (
    _collect_tuplet_events,
    _event_to_token,
    _full_measure_rest,
    _grace_mark_tokens,
    _is_complete_tuplet,
    _tuplet_emission_plan,
)
from .notation_body import _VOICE_LANE_SEPARATOR


def _text_anchors(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    anchors = _text_anchors_raw(
        score,
        text,
        accidental_mode=accidental_mode,
        polyphony_mode=polyphony_mode,
    )
    for anchor in anchors:
        anchor.start_utf16 = _utf16_offset(text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(text, anchor.end_utf16)
    anchors.sort(key=lambda anchor: (anchor.start_utf16, anchor.end_utf16))
    return anchors


def _text_anchors_raw(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    if not score.measures:
        return []

    lines = text.splitlines(keepends=True)
    lyric_line_count = sum(1 for line in lines if "/L:" in line)
    written_measures = list(_written_measures(score))
    current_tempo = score.tempo or DEFAULT_TEMPO
    tempo_line_count = 0
    for measure_index, measure in written_measures:
        (
            _lead_tokens,
            _prefix,
            _current_key,
            _current_beats,
            _current_beat_type,
            current_tempo,
            tempo_line,
        ) = _measure_lead_info(
            measure,
            measure.target_key,
            measure.beats_per_measure,
            measure.beat_type,
            current_tempo,
            tempo_in_header=measure_index == 0 and score.tempo == measure.tempo,
        )
        tempo_line_count += int(tempo_line is not None)
    first_measure_line = (
        len(lines) - len(written_measures) - tempo_line_count - lyric_line_count
    )
    if first_measure_line < 0:
        return []

    anchors: list[TextAnchor] = []
    seen: set[tuple[str, int, int, str]] = set()
    line_offset = sum(len(line) for line in lines[:first_measure_line])
    first_measure = score.measures[0]
    current_key = first_measure.target_key
    current_beats = first_measure.beats_per_measure
    current_beat_type = first_measure.beat_type
    current_tempo = score.tempo or DEFAULT_TEMPO
    line_index = first_measure_line
    for measure_index, measure in written_measures:
        (
            lead_tokens,
            prefix,
            current_key,
            current_beats,
            current_beat_type,
            current_tempo,
            tempo_line,
        ) = _measure_lead_info(
            measure,
            current_key,
            current_beats,
            current_beat_type,
            current_tempo,
            tempo_in_header=measure_index == 0 and score.tempo == measure.tempo,
        )
        if tempo_line is not None:
            line_offset += len(lines[line_index])
            line_index += 1
        line = lines[line_index].rstrip("\r\n")
        if measure_index == 0 and measure.repeat_start:
            prefix = "|: "
        event_cursor = _lead_skip_length(lead_tokens, prefix)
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
            has_leading_declaration=bool(lead_tokens or tempo_line),
        )
        for lane_index, events in enumerate(event_groups):
            if lane_index > 0:
                separator = line.find(_VOICE_LANE_SEPARATOR, event_cursor)
                if separator >= 0:
                    event_cursor = separator + 1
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
            if (
                plan.external_start is not None
                and slur_start >= 0
                and line[slur_start] == "("
            ):
                for source_id in group[plan.external_start].source_roles.get(
                    "slur_start", []
                ):
                    _append_anchor(
                        anchors,
                        seen,
                        source_id,
                        line_offset + slur_start,
                        line_offset + slur_start + 1,
                        "slur",
                    )
            if (
                plan.external_stop is not None
                and group_close >= 0
                and slur_end < len(line)
                and line[slur_end] == ")"
            ):
                for source_id in group[plan.external_stop].source_roles.get(
                    "slur_stop", []
                ):
                    _append_anchor(
                        anchors,
                        seen,
                        source_id,
                        line_offset + slur_end,
                        line_offset + slur_end + 1,
                        "slur",
                    )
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
    if event.kind == "rest":
        body_offset = token.find("0", body_start)
        for source_id in event.source_roles.get("note", []):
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
        for pitch in event.pitches:
            pitch_token = pitch_to_token(pitch, accidental_mode=accidental_mode)
            pitch_offset = token.find(pitch_token, pitch_cursor)
            if pitch_offset < 0:
                continue
            degree_match = re.search(r"[1-7]", pitch_token)
            if degree_match and pitch.source_id:
                start = absolute_start + pitch_offset + degree_match.start()
                _append_anchor(anchors, seen, pitch.source_id, start, start + 1, "note")
            if pitch.accidental_source_id:
                accidental_span = _accidental_span(pitch_token)
                if accidental_span:
                    _append_anchor(
                        anchors,
                        seen,
                        pitch.accidental_source_id,
                        absolute_start + pitch_offset + accidental_span[0],
                        absolute_start + pitch_offset + accidental_span[1],
                        "accidental",
                    )
                elif degree_match:
                    # In auto mode, a written accidental can be represented by
                    # the target-key spelling without an explicit #/b/n token.
                    # Keep the source clickable by anchoring it to the pitch
                    # digit instead of reporting it as an unmapped symbol.
                    degree_start = absolute_start + pitch_offset + degree_match.start()
                    _append_anchor(
                        anchors,
                        seen,
                        pitch.accidental_source_id,
                        degree_start,
                        degree_start + 1,
                        "accidental",
                    )
            pitch_cursor = pitch_offset + len(pitch_token)

    if event.slur_start:
        offset = token.find("(")
        if offset >= 0:
            for source_id in event.source_roles.get("slur_start", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "slur",
                )
    if event.slur_stop:
        offset = token.rfind(")")
        if offset >= 0:
            for source_id in event.source_roles.get("slur_stop", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "slur",
                )
    if event.tie_start:
        offset = token.rfind("~")
        if offset >= 0:
            for source_id in _role_sources_with_fallback(
                event, "tie_start", "slur_start"
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "tie",
                )
    if event.tie_stop:
        offset = token.find("~")
        if offset >= 0:
            for source_id in _role_sources_with_fallback(
                event, "tie_stop", "slur_stop"
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "tie",
                )

    if event.dotted:
        dot_offsets = [index for index, value in enumerate(token) if value == "."]
        if dot_offsets:
            dot_sources = event.source_roles.get("augmentation_dot", [])
            for dot_offset, source_id in zip(
                dot_offsets, dot_sources[: event.dotted], strict=False
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + dot_offset,
                    absolute_start + dot_offset + 1,
                    "augmentation_dot",
                )

    # Ordinary event tokens exclude prefix marks, while tuplet bodies include them.
    # Search through the token as well so dynamics/articulations inside $...$ groups
    # receive the same source anchors as their counterparts outside the group.
    prefix = line[segment_start : token_start + len(token)]
    prefix_base = absolute_start - (token_start - segment_start)
    _append_prefix_role_anchors(
        anchors,
        seen,
        event,
        prefix,
        prefix_base,
    )


def _role_sources_with_fallback(
    event: Event,
    role: str,
    fallback_role: str,
) -> list[str]:
    return event.source_roles.get(role) or event.source_roles.get(fallback_role, [])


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
        sources = event.source_roles.get(role, [])
        for source_id, mark in zip(sources, marks):
            mark_text = mark_token(mark)
            if not mark_text:
                continue
            rendered = f"^{mark_text}"
            offset = prefix.find(rendered, search_from)
            if offset < 0:
                offset = prefix.find(rendered)
            if offset < 0:
                continue
            _append_anchor(
                anchors,
                seen,
                source_id,
                absolute_start + offset,
                absolute_start + offset + len(rendered),
                role,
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
