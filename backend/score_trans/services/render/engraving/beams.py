"""按拍组和显式符杠边界绘制节奏线，保留跨声线的独立分组。"""

from __future__ import annotations

from fractions import Fraction

from ....models.score import (
    Event,
)
from .duration_layout import _rhythm_line_count, _rhythm_line_gap
from .layout_types import _SPANNER_STROKE, SpanLayout, _Anchor
from .pitch_layout import pitch_layouts
from .primitives import _line
from .scene import BBox, PublicationScene
from .span_sources import _span_attrs
from .style import PublicationStyle
from .tuplets import _event_tuplet_spans


def _draw_rhythm_lines(
    scene: PublicationScene,
    anchors: list[_Anchor],
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    baseline_anchors = [
        anchor
        for anchor in anchors
        if (
            (_rhythm_line_count(anchor.event) > 0 and not anchor.event.beams)
            or any(beam.number.isdigit() for beam in anchor.event.beams)
        )
    ]
    shared_baseline = (
        max(
            (_rhythm_line_base(anchor, style) for anchor in baseline_anchors),
            default=0.0,
        )
        if style is not None
        else None
    )
    maximum_level = max(
        (
            max(
                _rhythm_line_count(anchor.event),
                max(
                    (
                        int(beam.number)
                        for beam in anchor.event.beams
                        if beam.number.isdigit()
                    ),
                    default=0,
                ),
            )
            for anchor in anchors
        ),
        default=0,
    )
    for level in range(1, maximum_level + 1):
        run: list[_Anchor] = []
        for anchor in [*anchors, None]:
            eligible = (
                anchor is not None
                and _rhythm_line_count(anchor.event) >= level
                and not anchor.event.beams
            )
            if eligible and (
                not run or _rhythm_events_connect(run[-1].event, anchor.event)
            ):
                run.append(anchor)
                continue
            if run:
                _draw_rhythm_run(
                    scene,
                    run,
                    level,
                    left_limit=left_limit,
                    right_limit=right_limit,
                    style=style,
                    baseline=shared_baseline,
                    beat_boundaries=beat_boundaries,
                )
                run = []
            if eligible and anchor is not None:
                run = [anchor]
        _draw_explicit_beam_level(
            scene,
            anchors,
            level,
            left_limit=left_limit,
            right_limit=right_limit,
            style=style,
            baseline=shared_baseline,
            beat_boundaries=beat_boundaries,
        )


def _split_anchors_by_beat(
    anchors: list[_Anchor], beat_boundaries: list[Fraction]
) -> list[list[_Anchor]]:
    interiors = [boundary for boundary in beat_boundaries if boundary > 0]
    groups: list[list[_Anchor]] = [[anchors[0]]] if anchors else []
    for previous, current in zip(anchors, anchors[1:]):
        prev_start = previous.event.start
        curr_start = current.event.start
        crossed = (
            prev_start is not None
            and curr_start is not None
            and any(prev_start < boundary <= curr_start for boundary in interiors)
        )
        if crossed and not (
            _event_tuplet_spans(previous.event)
            and _rhythm_events_connect(previous.event, current.event)
        ):
            groups.append([current])
        else:
            groups[-1].append(current)
    return groups


def _draw_rhythm_segment(
    scene: PublicationScene,
    anchors: list[_Anchor],
    line_baseline: float,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    side_extent: float | None = None,
) -> None:
    source_ids = list(
        dict.fromkeys(
            source_id
            for anchor in anchors
            for source_id in (
                anchor.event.source_roles.get("note", []) or anchor.event.source_ids
            )
        )
    )
    if side_extent is None:
        side_extent = style.rhythm_line_side_extent if style else 12.0
    x1 = anchors[0].x - side_extent
    x2 = anchors[-1].x + side_extent
    if left_limit is not None:
        x1 = max(x1, left_limit)
    if right_limit is not None:
        x2 = min(x2, right_limit)
    if x2 <= x1:
        return
    stroke_width = style.rhythm_line_stroke_width if style else _SPANNER_STROKE
    source_ids_tuple = tuple(source_ids)
    layout = SpanLayout(
        "rhythm",
        BBox(
            x1,
            line_baseline - stroke_width / 2,
            x2 - x1,
            stroke_width,
        ),
        source_ids_tuple,
    )
    node = _line(
        "duration-line beam-line",
        x1,
        line_baseline,
        x2,
        line_baseline,
        stroke_width,
    )
    node.attrs.update(_span_attrs(layout))
    scene.add(node)
    scene.register_sources(list(layout.source_ids), layout.bbox)


def _draw_rhythm_run(
    scene: PublicationScene,
    anchors: list[_Anchor],
    level: int,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    baseline: float | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    line_baseline = (
        baseline
        if baseline is not None
        else max(_rhythm_line_base(anchor, style) for anchor in anchors)
    ) + (level - 1) * (style.rhythm_line_level_step if style else 6.0)
    if style is not None and style.break_beams_at_beat and beat_boundaries:
        groups = _split_anchors_by_beat(anchors, beat_boundaries)
        segment_extent: float | None = style.rhythm_line_break_segment_extent
    else:
        groups = [anchors]
        segment_extent = None
    for group in groups:
        _draw_rhythm_segment(
            scene,
            group,
            line_baseline,
            left_limit=left_limit,
            right_limit=right_limit,
            style=style,
            side_extent=segment_extent,
        )


def _draw_explicit_beam_level(
    scene: PublicationScene,
    anchors: list[_Anchor],
    level: int,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    baseline: float | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    runs: dict[tuple[str | None, str | None], list[_Anchor]] = {}
    for anchor in anchors:
        key = (anchor.event.staff, anchor.event.voice)
        run = runs.setdefault(key, [])
        status = next(
            (
                beam.status
                for beam in anchor.event.beams
                if beam.number.isdigit() and int(beam.number) == level
            ),
            None,
        )
        if status == "begin":
            if run:
                _draw_rhythm_run(
                    scene,
                    run,
                    level,
                    left_limit=left_limit,
                    right_limit=right_limit,
                    style=style,
                    baseline=baseline,
                    beat_boundaries=beat_boundaries,
                )
            runs[key] = [anchor]
        elif status == "continue" and run:
            run.append(anchor)
        elif status == "end" and run:
            run.append(anchor)
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )
            runs[key] = []
        elif status in {"forward-hook", "backward-hook"}:
            line_baseline = (
                baseline if baseline is not None else _rhythm_line_base(anchor, style)
            ) + (level - 1) * (style.rhythm_line_level_step if style else 6.0)
            if status == "forward-hook":
                hook_length = style.beam_hook_length if style else 18.0
                following = next((item for item in anchors if item.x > anchor.x), None)
                if following is not None:
                    hook_length = min(hook_length, (following.x - anchor.x) * 0.45)
                hook = [
                    _Anchor(anchor.x, anchor.y, anchor.bbox, anchor.event),
                    _Anchor(
                        anchor.x + hook_length,
                        anchor.y,
                        anchor.bbox,
                        anchor.event,
                    ),
                ]
            else:
                hook_length = style.beam_hook_length if style else 18.0
                preceding = next(
                    (item for item in reversed(anchors) if item.x < anchor.x), None
                )
                if preceding is not None:
                    hook_length = min(hook_length, (anchor.x - preceding.x) * 0.45)
                hook = [
                    _Anchor(
                        anchor.x - hook_length,
                        anchor.y,
                        anchor.bbox,
                        anchor.event,
                    ),
                    _Anchor(anchor.x, anchor.y, anchor.bbox, anchor.event),
                ]
            x1 = hook[0].x
            x2 = hook[1].x
            if left_limit is not None:
                x1 = max(x1, left_limit)
            if right_limit is not None:
                x2 = min(x2, right_limit)
            if x2 <= x1:
                continue
            stroke_width = style.rhythm_line_stroke_width if style else _SPANNER_STROKE
            source_ids = tuple(
                anchor.event.source_roles.get("note", []) or anchor.event.source_ids
            )
            layout = SpanLayout(
                "beam-hook",
                BBox(
                    x1,
                    line_baseline - stroke_width / 2,
                    x2 - x1,
                    stroke_width,
                ),
                source_ids,
            )
            node = _line(
                "duration-line beam-line",
                x1,
                line_baseline,
                x2,
                line_baseline,
                stroke_width,
            )
            node.attrs.update(_span_attrs(layout))
            scene.add(node)
            scene.register_sources(list(layout.source_ids), layout.bbox)
        elif run:
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )
            runs[key] = []
    for run in runs.values():
        if run:
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )


def _rhythm_line_base(anchor: _Anchor, style: PublicationStyle | None = None) -> float:
    resolved_style = style or PublicationStyle()
    return anchor.y + _rhythm_line_offset(anchor.event, resolved_style)


def _rhythm_line_offset(event: Event, style: PublicationStyle) -> float:
    rows = pitch_layouts(event, style)
    note_bottom = max((row.note_box.bottom for row in rows), default=0.0)
    return note_bottom + _rhythm_line_gap(event, style)


def _rhythm_events_connect(previous: Event, current: Event) -> bool:
    if previous.voice != current.voice or previous.staff != current.staff:
        return False
    if (
        previous.start is not None
        and current.start is not None
        and previous.start + previous.duration != current.start
    ):
        return False
    previous_spans = {span.id for span in _event_tuplet_spans(previous)}
    current_spans = {span.id for span in _event_tuplet_spans(current)}
    # An inferred beam should not merge ordinary notes on either side of a tuplet.
    return not (previous_spans or current_spans) or bool(previous_spans & current_spans)
