from __future__ import annotations

from typing import TYPE_CHECKING

from ..models.provenance.schemas import TextAnchor
from ..models.score import Event, JianpuScore

if TYPE_CHECKING:
    from .parse.notation_types import ParsedJianpuPart


def apply_text_anchors(score: JianpuScore, anchors: list[TextAnchor]) -> None:
    """Attach still-valid editor anchors to parsed events for SVG rendering."""
    events = [
        event
        for measure in score.measures
        for event in measure.events
        if event.source_start_utf16 is not None and event.source_end_utf16 is not None
    ]
    events.sort(key=lambda event: event.source_start_utf16 or 0)

    boundaries = {
        b.mark_offset: b
        for m in score.measures
        for b in m.text_blocks
        if b.mark_offset is not None
    }
    for anchor in anchors:
        if not anchor.valid:
            continue
        if anchor.role in {"wedge", "octave-shift"}:
            block = boundaries.get(anchor.start_utf16)
            if block and anchor.source_id not in block.direction_sources:
                block.direction_sources.append(anchor.source_id)
            continue
        event = _event_for_anchor(events, anchor)
        if event is None:
            continue
        if anchor.source_id not in event.source_ids:
            event.source_ids.append(anchor.source_id)
        role_sources = event.source_roles.setdefault(anchor.role, [])
        if anchor.source_id not in role_sources:
            role_sources.append(anchor.source_id)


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


def _event_for_anchor(events: list[Event], anchor: TextAnchor) -> Event | None:
    for event in events:
        start = event.source_start_utf16
        end = event.source_end_utf16
        if start is None or end is None:
            continue
        if start <= anchor.start_utf16 < end or (
            anchor.start_utf16 <= start < anchor.end_utf16
        ):
            return event

    if anchor.role in {
        "articulation",
        "ornament",
        "technical",
        "dynamic",
        "slur",
        "tie",
        "tuplet",
    }:
        return next(
            (
                event
                for event in events
                if event.source_start_utf16 is not None
                and event.source_start_utf16 >= anchor.end_utf16
                and event.source_start_utf16 - anchor.end_utf16 <= 16
            ),
            None,
        )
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
