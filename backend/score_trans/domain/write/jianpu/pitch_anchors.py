"""定位普通音、和弦、休止符及倚音的音级和变音记号。"""

from __future__ import annotations

import re

from ....models.common.types import AccidentalMode
from ....models.score import Event, JianpuPitch
from ...notation.accidentals import pitch_to_token
from ...notation.jianpu_tokens import duration_prefix, leading_decoration_length
from ...sources.provenance import slot_sources
from .anchor_ranges import AnchorRanges
from .event_tokens import _grace_mark_tokens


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
    anchors: AnchorRanges,
    event: Event,
    token: str,
    absolute_start: int,
    accidental_mode: AccidentalMode,
) -> None:
    body_start = _pitch_body_start(event, token, accidental_mode)
    if event.kind == "rest":
        offset = token.find("0", body_start)
        sources = event.source_roles.get("rest", event.source_roles.get("note", []))
        for source in sources:
            start = absolute_start + offset
            anchors.add(source, start, start + 1, "rest")
        return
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
            anchors.add(source, start, start + 1, "note")
        accidentals = _accidental_sources(event, pitch, ordinal)
        # 隐含变音仍用音级数字定位。
        left, right = _accidental_span(pitch_token) or degree_match.span()
        base = absolute_start + pitch_offset
        for source in accidentals:
            anchors.add(source, base + left, base + right, "accidental")
        pitch_cursor = pitch_offset + len(pitch_token)


def _accidental_sources(event: Event, pitch: JianpuPitch, ordinal: int) -> list[str]:
    if pitch.accidental_source_id:
        return [pitch.accidental_source_id]
    # 和弦中已有逐音来源时，无变音的音不能借用其他音的来源。
    if any(p.accidental_source_id for p in event.pitches):
        return []
    return slot_sources(event, "accidental", f"accidental:{pitch.token_index}", ordinal)


def _append_grace_anchors(
    anchors: AnchorRanges,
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
                anchors.add(pitch.source_id, start, start + len(token), "note")
            if pitch.accidental_source_id:
                left, right = _accidental_span(token) or (0, len(token))
                anchors.add(
                    pitch.accidental_source_id,
                    start + left,
                    start + right,
                    "accidental",
                )
            offset += len(token) + 1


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
