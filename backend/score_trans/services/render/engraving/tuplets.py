"""按嵌套层级定位连音组括线、数字和避让区间。"""

from __future__ import annotations

import math

from ....domain.score.voices import (
    LaneKey,
)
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
    SpanLayout,
    _Anchor,
    _TupletGroup,
)
from .primitives import _semantic_attrs, _sheared_text_ink, _text
from .scene import BBox, PublicationScene, SceneNode
from .span_sources import _span_attrs
from .style import PublicationStyle


def _draw_system_tuplets(
    scene: PublicationScene,
    lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]],
    style: PublicationStyle,
    system_node_start: int,
) -> None:
    slurs = [
        BBox(*(float(value) for value in bbox.split()))
        for node in scene.nodes[system_node_start:]
        if node.attrs.get("data-span-kind") == "slur"
        and isinstance(bbox := node.attrs.get("data-bbox"), str)
    ]
    upper_ink: list[BBox] = []
    for segments in sorted(lanes.values(), key=lambda segments: segments[0][0].y):
        groups: list[_TupletGroup] = []
        offset = 0
        # Keep each measure's split brackets and start/end markers.
        for anchors in segments:
            spans = _span_indices(anchors)
            for span_id, indices in spans.items():
                notes = [anchors[index] for index in indices]
                count, center, half_width = _group_geometry(notes, style)
                groups.append(
                    _TupletGroup(
                        span_id,
                        notes,
                        offset + indices[0],
                        offset + indices[-1],
                        center - half_width,
                        center + half_width,
                        min(
                            (
                                box.y
                                for anchor in notes
                                for box in anchor.notation_boxes
                            ),
                            default=min(anchor.bbox.y for anchor in notes),
                        ),
                        count,
                    )
                )
            offset += len(anchors)
        layers: dict[int, list[_TupletGroup]] = {}
        assigned: list[_TupletGroup] = []
        # Inner spans are normally shorter. Coincident spans arrive outer first.
        order = sorted(
            enumerate(groups), key=lambda item: (item[1].stop - item[1].start, -item[0])
        )
        for _, group in order:
            group.layer = 1 + max(
                (
                    other.layer
                    for other in assigned
                    if group.left < other.right and other.left < group.right
                ),
                default=-1,
            )
            layers.setdefault(group.layer, []).append(group)
            assigned.append(group)
        placed: list[_TupletGroup] = []
        for layer in sorted(layers):
            peers = sorted(layers[layer], key=lambda group: group.start)
            _position_tuplet_layer(peers, placed, upper_ink, slurs, style)
            placed.extend(peers)
        _draw_tuplets(scene, groups, style)
        upper_ink.extend(
            box
            for anchors in segments
            for anchor in anchors
            for box in anchor.notation_boxes
        )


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


def _position_tuplet_layer(
    groups: list[_TupletGroup],
    inner: list[_TupletGroup],
    upper_ink: list[BBox],
    slurs: list[BBox],
    style: PublicationStyle,
) -> None:
    gap = max(2.0, style.event_clearance / 2)
    half_stroke = _TUPLET_STROKE / 2
    run: list[_TupletGroup] = []
    low, high, preferred = -math.inf, math.inf, math.inf

    def flush() -> None:
        y = max(low, min(high, preferred))
        for member in run:
            member.y = y
        run.clear()

    for group in groups:
        rise = _tuplet_rise(group.count, style)
        ceiling = group.top - gap - half_stroke
        for child in inner:
            if group.left < child.right and child.left < group.right:
                ceiling = min(
                    ceiling,
                    child.y - _tuplet_layer_gap(child.count, style),
                )
        blockers = [
            box
            for box in upper_ink
            if box.x < group.right + half_stroke
            and group.left - half_stroke < box.x + box.width
        ]
        floor = max(
            (box.y + box.height + rise + gap for box in blockers), default=-math.inf
        )
        target = max(floor, min(ceiling, group.top - style.tuplet_bracket_offset))
        crossing_slurs = [
            box
            for box in slurs
            if box.x < group.right and group.left < box.x + box.width
        ]
        # Keep the shared level outside actual slur ink in the same passage.
        for box in crossing_slurs:
            above = box.y - gap - half_stroke
            below = box.y + box.height + rise + gap
            if target <= above or (
                target < below and (above >= floor or below > ceiling)
            ):
                ceiling = min(ceiling, above)
            else:
                floor = max(floor, below)
            target = max(floor, min(ceiling, target))
        if floor > ceiling:
            # A crowded imported layout can leave no corridor between voices.
            # Clear only the ink this bracket actually encounters.
            for box in sorted(
                blockers + crossing_slurs,
                key=lambda box: box.y + box.height,
                reverse=True,
            ):
                if (
                    ceiling + gap + half_stroke > box.y
                    and ceiling - rise - gap < box.y + box.height
                ):
                    ceiling = box.y - gap - half_stroke
            floor = ceiling
        target = max(floor, min(ceiling, group.top - style.tuplet_bracket_offset))
        floor = max(floor, target - style.tuplet_stack_gap / 2)
        if run and (
            run[-1].stop + 1 != group.start
            or run[-1].count != group.count
            or max(low, floor) > min(high, ceiling)
        ):
            flush()
            low, high, preferred = -math.inf, math.inf, math.inf
        run.append(group)
        low, high, preferred = (
            max(low, floor),
            min(high, ceiling),
            min(preferred, target),
        )
    flush()


def _draw_tuplets(
    scene: PublicationScene, groups: list[_TupletGroup], style: PublicationStyle
) -> None:
    for placement in groups:
        group = placement.anchors
        first, last = group[0], group[-1]
        count, y = placement.count, placement.y
        center = (placement.left + placement.right) / 2
        number_ink = _tuplet_number_ink(count, style)
        gap_half = number_ink.width / 2 + style.tuplet_number_gap
        source_ids = tuple(
            dict.fromkeys(
                source_id
                for item in group
                for source_id in item.event.source_roles.get("tuplet", [])
            )
        )
        arc_stroke = _TUPLET_STROKE
        sx, ex = placement.left, placement.right
        rise = style.tuplet_arc_height
        line_y = y - rise
        span = ex - sx
        left_x, right_x = center - gap_half, center + gap_half
        # Reserve flat shoulders between the curved ends and the group number.
        bend = min(rise * 1.55, (left_x - sx) * 0.72)
        left_bend, right_bend = sx + bend, ex - bend
        control_y = y - rise * 0.55
        left_control = left_bend - bend * 0.55
        right_control = right_bend + bend * 0.55
        first_span = _tuplet_span_for_event(first.event, placement.id)
        last_span = _tuplet_span_for_event(last.event, placement.id)
        first_started = bool(first_span and first_span.start)
        last_stopped = bool(last_span and last_span.stop)
        continuation = (
            "start"
            if first_started and not last_stopped
            else "end"
            if last_stopped and not first_started
            else "none"
        )
        layout = SpanLayout(
            "tuplet",
            BBox(
                sx - arc_stroke / 2,
                y - _tuplet_rise(count, style),
                span + arc_stroke,
                _tuplet_rise(count, style) + arc_stroke / 2,
            ),
            source_ids,
            continuation,
        )
        scene.add(
            SceneNode(
                "path",
                {
                    "class": "tuplet-bracket",
                    "stroke-width": arc_stroke,
                    "d": (
                        f"M {sx:g} {y:g} "
                        f"C {sx:g} {control_y:g} {left_control:g} {line_y:g} "
                        f"{left_bend:g} {line_y:g} H {left_x:g} "
                        f"M {right_x:g} {line_y:g} H {right_bend:g} "
                        f"C {right_control:g} {line_y:g} {ex:g} {control_y:g} "
                        f"{ex:g} {y:g}"
                    ),
                    **_span_attrs(layout, role="tuplet"),
                },
            )
        )
        scene.register_sources(list(layout.source_ids), layout.bbox)
        number_baseline = line_y - (number_ink.top + number_ink.bottom) / 2
        scene.add(
            _text(
                "tuplet-number",
                center - (number_ink.left + number_ink.right) / 2,
                number_baseline,
                str(count),
                style.annotation_size,
                shear_x=_TUPLET_NUMBER_SHEAR,
                attrs={
                    **_semantic_attrs("tuplet", list(layout.source_ids)),
                    "data-span-kind": "tuplet-number",
                },
                interaction_bbox=layout.bbox,
            )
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
