from __future__ import annotations

from typing import TYPE_CHECKING

from ...models.provenance.schemas import TextAnchor
from ...models.score import Event, JianpuPitch, JianpuScore
from ..notation.performance_marks import mark_for_token

if TYPE_CHECKING:
    from ..parse.notation_types import ParsedJianpuPart


def apply_text_anchors(score: JianpuScore, anchors: list[TextAnchor]) -> None:
    """Attach still-valid editor anchors to parsed events for SVG rendering."""
    events = _ordered_events(score)
    text = score.notation_text.encode("utf-16-le")
    prefixes = {offset: event for event in events for offset in event.prefix_offsets}
    grace = _grace_offsets(events)
    boundaries = _direction_sources(score)
    for anchor in anchors:
        if not anchor.valid:
            continue
        pitch = grace.get(anchor.start_utf16)
        if pitch is not None:
            _bind_grace(pitch, anchor)
            continue
        if anchor.role in {"wedge", "octave-shift"}:
            block = boundaries.get(anchor.start_utf16)
            if block is not None:
                _add_source(block, anchor.source_id)
            continue
        _bind_event(events, prefixes, anchor, text)


def _grace_offsets(events: list[Event]) -> dict[int, JianpuPitch]:
    return {
        offset: pitch
        for event in events
        for pitch in (*event.grace_before, *event.grace_after)
        if pitch.grace_span_utf16
        for offset in range(*pitch.grace_span_utf16)
    }


def _bind_grace(pitch: JianpuPitch, anchor: TextAnchor) -> None:
    span = pitch.grace_span_utf16
    if anchor.role == "note" and span == (anchor.start_utf16, anchor.end_utf16):
        pitch.source_id = anchor.source_id
    elif (
        anchor.role == "accidental"
        and span
        and anchor.start_utf16 < anchor.end_utf16 <= span[1]
    ):
        pitch.accidental_source_id = anchor.source_id


def _ordered_events(score: JianpuScore) -> list[Event]:
    events = [
        event
        for measure in score.measures
        for event in measure.events
        if event.source_start_utf16 is not None and event.source_end_utf16 is not None
    ]
    events.sort(key=lambda event: event.source_start_utf16 or 0)
    return events


def _matches_dynamic(event: Event, anchor: TextAnchor, text: bytes) -> bool:
    if anchor.role != "dynamic":
        return True
    token = text[2 * anchor.start_utf16 : 2 * anchor.end_utf16]
    return event.dynamic is not None and token == ("\\" + event.dynamic).encode(
        "utf-16-le"
    )


def _bind_slot(event: Event, anchor: TextAnchor, text: bytes, index: int) -> None:
    role = anchor.role
    if role in {"technical", "articulation", "ornament"}:
        raw = text[2 * anchor.start_utf16 : 2 * anchor.end_utf16].decode(
            "utf-16-le", "replace"
        )
        mark = mark_for_token(raw.removeprefix("^"))
        if mark and mark.category == role:
            event.source_slots[mark.id] = index
    elif role in {"note", "accidental", "augmentation_dot"}:
        start = (event.source_start_utf16 or 0) + event.member_offset
        before = text[2 * start : 2 * anchor.start_utf16].decode("utf-16-le", "replace")
        position = (
            len(before) - len(before.rstrip("."))
            if role == "augmentation_dot"
            else before.count("+")
        )
        event.source_slots[f"{role}:{position}"] = index


def _add_source(ids: list[str], source_id: str) -> None:
    if source_id not in ids:
        ids.append(source_id)


def _direction_sources(score: JianpuScore) -> dict[int, list[str]]:
    return {
        b.mark_offset: b.direction_sources
        for m in score.measures
        for b in m.text_blocks
        if b.mark_offset is not None
    }


def _anchor_role(event: Event, anchor: TextAnchor) -> str:
    # SVG spans consume separate endpoints. In ~1~ the first tilde ends a tie.
    if anchor.role not in {"slur", "tie"}:
        return anchor.role
    starts = getattr(event, f"{anchor.role}_start")
    stops = getattr(event, f"{anchor.role}_stop")
    if starts and stops:
        leading = anchor.start_utf16 <= (event.source_start_utf16 or 0)
        starts = leading if anchor.role == "slur" else not leading
    return f"{anchor.role}_start" if starts else f"{anchor.role}_stop"


def apply_text_anchors_to_parts(
    parts: list[ParsedJianpuPart],
    anchors: list[TextAnchor],
) -> None:
    """Rebase document-level UTF-16 anchors onto each parsed part."""
    for part in parts:
        local_anchors = [
            anchor.model_copy(
                update={
                    "start_utf16": anchor.start_utf16 - part.body_start_utf16,
                    "end_utf16": anchor.end_utf16 - part.body_start_utf16,
                }
            )
            for anchor in anchors
            if anchor.start_utf16 >= part.body_start_utf16
            and anchor.end_utf16 <= part.body_end_utf16
        ]
        apply_text_anchors(part.score, local_anchors)


def _member_for_anchor(events: list[Event], first: Event, anchor: TextAnchor) -> Event:
    """Members share the group bounds, but each prefix belongs to the next body."""
    if not first.member_offset:
        return first
    last = first
    for member in events:
        if member.source_start_utf16 != first.source_start_utf16:
            continue
        last = member
        start = (member.source_start_utf16 or 0) + member.member_offset
        if anchor.start_utf16 < start + len(member.source_token or ""):
            return member
    return last


def _event_for_anchor(events: list[Event], anchor: TextAnchor) -> Event | None:
    for event in events:
        start = event.source_start_utf16
        end = event.source_end_utf16
        if start is None or end is None:
            continue
        if start <= anchor.start_utf16 < end or (
            anchor.start_utf16 <= start < anchor.end_utf16
        ):
            return _member_for_anchor(events, event, anchor)

    return None


def merged_event_sources(events: list[Event]) -> tuple[list[str], dict[str, list[str]]]:
    """Keep each source link once, including the mark it came from."""
    sources: dict[str, None] = {}
    roles: dict[str, dict[str, None]] = {}
    for event in events:
        sources.update(dict.fromkeys(event.source_ids))
        for role, ids in event.source_roles.items():
            roles.setdefault(role, {}).update(dict.fromkeys(ids))
    return list(sources), {role: list(ids) for role, ids in roles.items()}


def slot_sources(event: Event, role: str, key: str, ordinal: int) -> list[str]:
    """Text anchors may have gaps. Only use ordinal order for directly imported events."""
    ids = event.source_roles.get(role, [])
    index = event.source_slots.get(key) if event.source_slots else ordinal
    return [] if index is None else ids[index : index + 1]


def _bind_event(
    events: list[Event], prefixes: dict[int, Event], anchor: TextAnchor, text: bytes
) -> None:
    event = prefixes.get(anchor.start_utf16) or _event_for_anchor(events, anchor)
    if event is None or not _matches_dynamic(event, anchor, text):
        return
    _add_source(event.source_ids, anchor.source_id)
    role_sources = event.source_roles.setdefault(_anchor_role(event, anchor), [])
    _add_source(role_sources, anchor.source_id)
    _bind_slot(event, anchor, text, role_sources.index(anchor.source_id))
