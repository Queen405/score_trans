from __future__ import annotations
from ....models.score import (
    Event,
    TupletSpan,
)
from .duration_layout import triplet_fragment
from .fonts import (
    font_registry,
)
from .geometry_types import InkBox
from .layout_types import (
    _TUPLET_NUMBER_SHEAR,
    _TUPLET_STROKE,
    _Anchor,
)
from .primitives import _sheared_text_ink
from .style import PublicationStyle


def _span_indices(anchors: list[_Anchor]) -> dict[str, list[int]]:
    spans: dict[str, list[int]] = {}
    for index, anchor in enumerate(anchors):
        for span in _event_tuplet_spans(anchor.event):
            key = f"fragment-{index}" if triplet_fragment(anchor.event) else span.id
            spans.setdefault(key, []).append(index)
    return spans


def _group_geometry(
    notes: list[_Anchor], style: PublicationStyle
) -> tuple[int, float, float]:
    event = notes[0].event
    count = event.tuplet_count or (3 if triplet_fragment(event) else len(notes))
    center = (notes[0].x + notes[-1].x) / 2
    half_width = max(
        (notes[-1].x - notes[0].x) / 2 + style.tuplet_arc_extend,
        _tuplet_number_gap_half(count, style) + style.tuplet_arc_height,
    )
    return count, center, half_width


def _tuplet_number_ink(count: int, style: PublicationStyle) -> InkBox:
    left, top, right, bottom = font_registry().ink_bounds(
        str(count), style.annotation_size
    )
    return _sheared_text_ink(InkBox(left, top, right, bottom), _TUPLET_NUMBER_SHEAR)


def _tuplet_number_gap_half(count: int, style: PublicationStyle) -> float:
    return _tuplet_number_ink(count, style).width / 2 + style.tuplet_number_gap


def _tuplet_rise(count: int, style: PublicationStyle) -> float:
    _, top, _, bottom = font_registry().ink_bounds(str(count), style.annotation_size)
    return style.tuplet_arc_height + max(_TUPLET_STROKE / 2, (bottom - top) / 2)


def _tuplet_reserve(event: Event, style: PublicationStyle) -> float:
    spans = len(_event_tuplet_spans(event))
    if not spans:
        return 0.0
    return (
        style.tuplet_bracket_offset
        + _tuplet_rise(event.tuplet_count or 3, style)
        + (spans - 1) * _tuplet_layer_gap(event.tuplet_count or 3, style)
    )


def _tuplet_layer_gap(count: int, style: PublicationStyle) -> float:
    return max(
        style.tuplet_stack_gap,
        _tuplet_rise(count, style)
        + max(2.0, style.event_clearance / 2)
        + _TUPLET_STROKE / 2,
    )


def _event_tuplet_spans(event: Event) -> tuple[TupletSpan, ...]:
    if triplet_fragment(event):
        return (TupletSpan("triplet-fragment", start=True, stop=True),)
    if event.tuplet_spans:
        return tuple(event.tuplet_spans)
    if event.tuplet_id:
        return (
            TupletSpan(
                event.tuplet_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            ),
        )
    return ()


def _tuplet_span_for_event(event: Event, span_id: str) -> TupletSpan | None:
    return next(
        (
            span
            for span in _event_tuplet_spans(event)
            if span.id == span_id or triplet_fragment(event)
        ),
        None,
    )
