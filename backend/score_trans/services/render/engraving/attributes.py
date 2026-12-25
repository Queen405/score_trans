"""调号、拍号与小节号的测量和避让。"""

from __future__ import annotations

from ....domain.notation.measure_meter import effective_meter
from ....models.score import (
    Measure,
)
from .fonts import (
    font_registry,
)
from .geometry_types import InkBox
from .layout_types import _MEASURE_ATTRIBUTE_INSET, _System
from .style import PublicationStyle


def _measure_attribute_labels(measure: Measure) -> tuple[str, str]:
    beats, beat_type = effective_meter(measure)
    return f"1={measure.target_key}", f"{beats}/{beat_type}"


def _measure_number_baseline(style: PublicationStyle) -> float:
    bar_top = style.event_baseline - style.note_size * (0.30 + 1.25 / 2)
    return bar_top - 2 * style.event_clearance


def _measure_attribute_box(label: str, style: PublicationStyle) -> InkBox:
    left, top, right, bottom = font_registry().ink_bounds(
        label, style.annotation_size, style.score_label_weight
    )
    return InkBox(
        _MEASURE_ATTRIBUTE_INSET + left, top, _MEASURE_ATTRIBUTE_INSET + right, bottom
    )


def _changed_measure_attributes(
    current: list[Measure | None], preceding: list[Measure | None]
) -> dict[int, tuple[str, ...]]:
    labels = {
        index: _measure_attribute_labels(measure)
        for index, measure in enumerate(current)
        if measure is not None
    }
    previous_labels = {
        index: _measure_attribute_labels(measure)
        for index, measure in enumerate(preceding)
        if measure is not None
    }
    attributes: dict[int, list[str]] = {}
    for attribute_index in (0, 1):
        changed = [
            index
            for index, pair in labels.items()
            if index in previous_labels
            and pair[attribute_index] != previous_labels[index][attribute_index]
        ]
        if not changed:
            continue
        # A score-wide change needs one label. Distinct staff settings still
        # need their own labels at the parts that actually change.
        if len({pair[attribute_index] for pair in labels.values()}) == 1:
            changed = [next(iter(labels))]
        for index in changed:
            attributes.setdefault(index, []).append(labels[index][attribute_index])
    return {index: tuple(values) for index, values in attributes.items()}


def _initial_attribute_changes(
    pair: tuple[str, str], baseline: tuple[str, str]
) -> list[str]:
    return [
        value
        for value, original in zip(pair, baseline, strict=True)
        if value != original
    ]


def _initial_measure_attributes(
    current: list[Measure | None],
) -> dict[int, tuple[str, ...]]:
    """页眉展示首个分谱；其他分谱在首 cell 标出不同的初始调拍。"""
    labels = [
        _measure_attribute_labels(measure) if measure is not None else None
        for measure in current
    ]
    baseline = next((pair for pair in labels if pair is not None), None)
    if baseline is None:
        return {}
    attributes: dict[int, list[str]] = {}
    for index, pair in enumerate(labels):
        if pair is None:
            continue
        values = _initial_attribute_changes(pair, baseline)
        if values:
            attributes[index] = values
    return {index: tuple(values) for index, values in attributes.items()}


def _system_measure_attribute_rows(
    system: _System, part_index: int, style: PublicationStyle, content_top: float
) -> tuple[dict[int, tuple[tuple[str, float], ...]], float]:
    lines_by_measure = {}
    for cell, width in zip(system.cells, system.widths, strict=True):
        labels = cell.attributes.get(part_index)
        if not labels:
            continue
        combined = "  ".join(labels)
        lines_by_measure[cell.index] = (
            (combined,)
            if _measure_attribute_box(combined, style).right <= width - 4.0
            else labels
        )
    if not lines_by_measure:
        return {}, content_top
    boxes = [
        _measure_attribute_box(label, style)
        for lines in lines_by_measure.values()
        for label in lines
    ]
    ink_top = min(box.top for box in boxes)
    ink_bottom = max(box.bottom for box in boxes)
    step = ink_bottom - ink_top + style.event_clearance
    max_lines = max(map(len, lines_by_measure.values()))
    # Keep the first line at a shared baseline above the already measured
    # numbers, tempo, notes, and ornaments throughout this system.
    baseline = content_top - style.event_clearance - ink_bottom - (max_lines - 1) * step
    return {
        index: tuple(
            (label, baseline + line * step) for line, label in enumerate(lines)
        )
        for index, lines in lines_by_measure.items()
    }, baseline + ink_top


def _tempo_header_min_width(measure: Measure, style: PublicationStyle) -> float:
    labels = [
        (str(measure.display_number), style.measure_number_size),
        (f"♩={measure.tempo}", style.annotation_size),
    ]
    if measure.repeat_count > 1:
        labels.append((f"*{measure.repeat_count}", style.measure_number_size))
    widths = [
        font_registry().measure(label, size, style.score_label_weight)
        for label, size in labels
    ]
    return 14.0 + sum(widths) + 6.0 * (len(widths) - 1)
