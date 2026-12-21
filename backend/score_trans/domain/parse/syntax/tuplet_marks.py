from __future__ import annotations
from ....models.score import (
    Event,
)
from ...notation.performance_marks import (
    normalize_event_marks,
)
from .parse_events import (
    _append_unique_mark,
    _unique_marks,
)
from ..score_state import PendingMarks


def _remember_mark(pending: PendingMarks, mark: tuple[str, str]) -> None:
    kind, name = mark
    if kind == "dynamic":
        pending.dynamic = name
    elif kind == "ornament":
        _append_unique_mark(pending.ornaments, name)
    elif kind == "technical":
        _append_unique_mark(pending.technical, name)
    elif kind == "spanner":
        pending.slide = True
    else:
        _append_unique_mark(pending.articulations, name)


def _apply_articulations(
    event: Event, pending: PendingMarks, inline_articulations: list[str]
) -> None:
    event_articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    event_articulations = _unique_marks(
        event_articulations,
        pending.articulations,
        inline_articulations,
    )
    if event_articulations:
        event.articulations = event_articulations
        event.articulation = event_articulations[0]


def _apply_marks(
    event: Event, pending: PendingMarks, inline_marks: list[tuple[str, str]]
) -> None:
    inline_articulations = [
        name for kind, name in inline_marks if kind == "articulation"
    ]
    inline_ornaments = [name for kind, name in inline_marks if kind == "ornament"]
    inline_technical = [name for kind, name in inline_marks if kind == "technical"]
    has_slide = pending.slide or any(kind == "spanner" for kind, _name in inline_marks)
    inline_dynamic = next(
        (name for kind, name in reversed(inline_marks) if kind == "dynamic"),
        None,
    )
    if inline_dynamic or pending.dynamic:
        event.dynamic = inline_dynamic or pending.dynamic
    _apply_articulations(event, pending, inline_articulations)
    event.ornaments = _unique_marks(
        list(event.ornaments),
        pending.ornaments,
        inline_ornaments,
    )
    event.technical = _unique_marks(
        list(event.technical),
        pending.technical,
        inline_technical,
    )
    event.slide_stop = has_slide
    normalize_event_marks(event)
