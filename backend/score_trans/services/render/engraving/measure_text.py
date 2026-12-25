"""按歌词起拍和音符位置排字。测量与实际绘制共用文字布局。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from fractions import Fraction

from ....models.score import Measure, TextBlock
from .cells import _spacing_profile
from .chords import (
    ChordBandContext,
    draw_chord_text,
    measure_chord_blocks,
    measure_chord_layouts,
)
from .fonts import font_registry
from .geometry import measure_event_ink
from .layout_types import TextLayout, _PitchOverrides
from .measure_frame import MeasureFrame
from .pitch_offsets import _event_pitch_override
from .primitives import _text
from .scene import BBox, PublicationScene
from .style import PublicationStyle
from .range_ink import _upper_range_top, RowRanges, range_layouts, lyric_links
from .text_blocks import _measure_text_blocks
from .text_metrics import lyric_display_text, lyric_text_box


def _lookup_event_x(
    event_spans: list[tuple[Fraction, Fraction, float]], start: Fraction
) -> float:
    """按事件实际 x 坐标定位：start 被某事件跨度覆盖时返回该事件 x（歌词
    词元默认 1 拍，start 可能落在长音符内部，与 _apply_lyrics 的附着规则
    一致）；落入事件间隙时在相邻事件 start 点间线性插值；越界钳制端点。"""
    for span_start, span_end, span_x in event_spans:
        if span_start <= start < span_end:
            return span_x
    points = [(span_start, span_x) for span_start, _span_end, span_x in event_spans]
    if start <= points[0][0]:
        return points[0][1]
    if start >= points[-1][0]:
        return points[-1][1]
    pairs = zip(points, points[1:], strict=True)
    for (prev_start, prev_x), (next_start, next_x) in pairs:
        if prev_start <= start <= next_start:
            span = next_start - prev_start
            ratio = float((start - prev_start) / span) if span > 0 else 0.0
            return prev_x + (next_x - prev_x) * ratio
    return points[-1][1]


def _event_attachments_bottom(
    measure: Measure,
    style: PublicationStyle,
    pitch_overrides: _PitchOverrides | None,
) -> float:
    """Bottom of note/rhythm attachments relative to staff origin, lyrics excluded."""
    return max(
        (
            style.event_baseline
            + measure_event_ink(
                replace(event, lyric=None, lyrics={}),
                style,
                pitch_rows=_event_pitch_override(pitch_overrides, event),
            ).bottom
            for event in measure.events
        ),
        default=style.event_baseline,
    )


def _measure_obstacle_bottom(
    measure: Measure,
    style: PublicationStyle,
    pitch_overrides: _PitchOverrides | None,
) -> float:
    """Bottom of notes, attachments and range marks, relative to staff origin."""
    event_bottom = _event_attachments_bottom(measure, style, pitch_overrides)
    if not measure.ranges:
        return event_bottom
    range_bottom = max(
        (
            layout.bbox.y + layout.bbox.height
            for layout in range_layouts(
                measure, 0.0, 100.0, 0.0, event_bottom, {}, style
            )
        ),
        default=event_bottom,
    )
    return max(event_bottom, range_bottom)


def _lyric_row_ink_extents(
    measure_items: list[tuple[Measure, _PitchOverrides | None]],
    style: PublicationStyle,
) -> tuple[dict[int, float], dict[int, float], float]:
    verse_tops: dict[int, float] = {}
    verse_bottoms: dict[int, float] = {}
    obstacle_bottom = style.event_baseline
    reg = font_registry()
    for measure, pitch_overrides in measure_items:
        obstacle_bottom = max(
            obstacle_bottom,
            _measure_obstacle_bottom(measure, style, pitch_overrides),
        )
        for block in _measure_text_blocks(measure):
            if block.role != "lyric":
                continue
            size = block.font_size or style.lyric_size
            _, ink_top, _, ink_bottom = reg.ink_bounds(
                lyric_display_text(block.text), size, 500
            )
            verse = block.lyric_verse or 1
            verse_tops[verse] = (
                min(verse_tops[verse], ink_top) if verse in verse_tops else ink_top
            )
            verse_bottoms[verse] = (
                max(verse_bottoms[verse], ink_bottom)
                if verse in verse_bottoms
                else ink_bottom
            )
    return verse_tops, verse_bottoms, obstacle_bottom


def _first_verse_baseline_offset(
    verse_top: float, obstacle_bottom: float, style: PublicationStyle
) -> float:
    return obstacle_bottom + style.lyric_clearance - verse_top


def _lyric_verse_baselines(
    measure_items: list[tuple[Measure, _PitchOverrides | None]],
    style: PublicationStyle,
) -> dict[int, float]:
    """Compute one shared baseline offset per lyric verse for a system row.

    Offsets are relative to the y origin passed to _measure_text_layout. They are
    computed once across the whole row and chained by uniform verse pitch so one
    measure's punctuation or brackets never shift other measures' baselines.
    """
    verse_tops, verse_bottoms, obstacle_bottom = _lyric_row_ink_extents(
        measure_items, style
    )
    if not verse_tops:
        return {}
    verses = sorted(verse_tops)
    baselines: dict[int, float] = {
        verses[0]: _first_verse_baseline_offset(
            verse_tops[verses[0]], obstacle_bottom, style
        )
    }
    inter_verse_gap = style.lyric_verse_clearance
    for prev, curr in zip(verses, verses[1:]):
        prev_bottom = baselines[prev] + verse_bottoms[prev]
        baselines[curr] = prev_bottom + inter_verse_gap - verse_tops[curr]
    return baselines


def _measure_text_layout(
    measure: Measure,
    x: float,
    width: float,
    y: float,
    style: PublicationStyle,
    *,
    event_spans: list[tuple[Fraction, Fraction, float]] | None = None,
    shared_positions: dict[Fraction, float] | None = None,
    pitch_overrides: _PitchOverrides | None = None,
    lyric_baselines: Mapping[int, float] | None = None,
) -> list[TextLayout]:
    blocks = _measure_text_blocks(measure)
    if not (blocks or measure.ranges or measure_chord_blocks(measure)):
        return []

    event_bottom = _event_attachments_bottom(measure, style, pitch_overrides)
    inner_left = x + style.barline_gutter
    inner_right = x + width - style.barline_gutter
    time_positions = (
        shared_positions
        if shared_positions is not None
        else (
            {}
            if event_spans
            else _spacing_profile([measure], style).positions(inner_left, inner_right)
        )
    )
    layouts: list[TextLayout] = []
    layouts.extend(
        range_layouts(
            measure,
            inner_left,
            inner_right,
            _upper_range_top(measure, y, style, pitch_overrides),
            y + event_bottom,
            time_positions,
            style,
        )
    )
    event_bottom = max(
        [event_bottom, *[item.bbox.y + item.bbox.height - y for item in layouts]]
    )
    previous_bottom = event_bottom
    verse_offsets = (
        dict(lyric_baselines)
        if lyric_baselines is not None
        else _lyric_verse_baselines([(measure, pitch_overrides)], style)
    )
    blocks.sort(
        key=lambda block: (
            0 if block.role == "lyric" else 1,
            (block.lyric_verse or 1) if block.role == "lyric" else 0,
            block.start or Fraction(0),
        )
    )

    # 同一行内同一段歌词共用一条水平基线，各段基线由整行统一计算。
    for index, block in enumerate(blocks):
        next_block = None
        font_size = block.font_size or (
            style.lyric_size if block.role == "lyric" else style.annotation_size
        )
        display_text = (
            lyric_display_text(block.text) if block.role == "lyric" else block.text
        )
        ink_left, ink_top, ink_right, ink_bottom = font_registry().ink_bounds(
            display_text, font_size, 500
        )
        advance = font_registry().measure(display_text, font_size, 500)
        if block.start is not None and block.start in time_positions:
            center_x = time_positions[block.start]
        elif block.start is not None and event_spans:
            center_x = _lookup_event_x(event_spans, block.start)
        else:
            center_x = x + width / 2
        if block.role == "lyric":
            verse = block.lyric_verse or 1
            if verse not in verse_offsets:
                verse_offsets.update(
                    _lyric_verse_baselines([(measure, pitch_overrides)], style)
                )
            baseline = y + verse_offsets[verse]
        else:
            baseline = max(
                y + style.base_staff_height + style.text_lane_clearance,
                y + previous_bottom + style.text_lane_gap - ink_top,
            )
        if block.role == "lyric":
            next_block = _following_lyric(blocks, index)
            melisma = _is_melisma(block, next_block)
            lyric_box = lyric_text_box(display_text, font_size, melisma=melisma)
            center_x = max(
                x - lyric_box.left,
                min(x + width - lyric_box.right, center_x),
            )
            bbox = BBox(
                center_x + lyric_box.left,
                baseline + lyric_box.top,
                lyric_box.width,
                lyric_box.bottom - lyric_box.top,
            )
        else:
            bbox = BBox(
                center_x + ink_left - advance / 2,
                baseline + ink_top,
                ink_right - ink_left,
                ink_bottom - ink_top,
            )
        layouts.append(
            _positioned_text(
                block, bbox, index, font_size, next_block, measure.duration
            )
        )
        if block.role != "lyric":
            previous_bottom = max(previous_bottom, bbox.y + bbox.height - y)
    layouts.extend(
        measure_chord_layouts(
            measure,
            ChordBandContext(x, width, y, style, time_positions, pitch_overrides),
        )
    )
    return layouts


def _draw_measure_text(
    scene: PublicationScene,
    ranges: RowRanges,
    frame: MeasureFrame,
    *,
    event_spans: list[tuple[Fraction, Fraction, float]] | None = None,
    shared_positions: dict[Fraction, float] | None = None,
    pitch_overrides: _PitchOverrides | None = None,
) -> None:
    measure, style = frame.measure, frame.style
    x, width = frame.x, frame.width
    y = frame.y + frame.part_layout.text_offset
    layouts = _measure_text_layout(
        measure,
        x,
        width,
        y,
        style,
        event_spans=event_spans,
        shared_positions=shared_positions,
        pitch_overrides=pitch_overrides,
        lyric_baselines=frame.part_layout.lyric_baselines,
    )
    positions = dict(shared_positions or {})
    positions.update({start: px for start, _, px in event_spans or []})
    lyric_links(scene, layouts, measure, positions, x + width - style.barline_gutter)
    for layout in layouts:
        if layout.role == "range":
            ranges.add(scene, layout, measure.ranges[layout.lane_index])
            continue
        if layout.role == "chord":
            draw_chord_text(scene, layout, x, width, style)
            continue
        weight = 500 if layout.role == "lyric" else 400
        ink_left, ink_top, _right, _bottom = font_registry().ink_bounds(
            layout.text,
            layout.font_size,
            weight,
        )
        advance = font_registry().measure(layout.text, layout.font_size, weight)
        if layout.role == "lyric":
            text_x = layout.bbox.x - ink_left
            text_anchor = "start"
        else:
            # 注解/表情保持居中：anchor="middle" 以 advance 居中。
            text_x = layout.bbox.x + advance / 2 - ink_left
            text_anchor = "middle"
        node = _text(
            "lyric" if layout.role == "lyric" else "annotation",
            text_x,
            layout.bbox.y - ink_top,
            layout.text,
            layout.font_size,
            anchor=text_anchor,
        )
        node.attrs["data-bbox"] = layout.bbox.as_data()
        node.attrs["data-content-start"] = (
            x if layout.role == "lyric" else x + style.barline_gutter
        )
        node.attrs["data-content-end"] = (
            x + width if layout.role == "lyric" else x + width - style.barline_gutter
        )
        scene.add(node)


def _following_lyric(blocks: list[TextBlock], index: int) -> TextBlock | None:
    block = blocks[index]
    return next(
        (
            candidate
            for candidate in blocks[index + 1 :]
            if candidate.role == "lyric"
            and (candidate.lyric_verse or 1) == (block.lyric_verse or 1)
        ),
        None,
    )


def _is_melisma(block: TextBlock, next_block: TextBlock | None) -> bool:
    return bool(
        next_block
        and next_block.start is not None
        and block.duration is not None
        and next_block.start > (block.start or Fraction()) + block.duration
    )


def _positioned_text(
    block: TextBlock,
    bbox: BBox,
    index: int,
    font_size: float,
    next_block: TextBlock | None,
    duration: Fraction,
) -> TextLayout:
    return TextLayout(
        lyric_display_text(block.text) if block.role == "lyric" else block.text,
        bbox,
        "lyric" if block.role == "lyric" else "annotation",
        index,
        font_size,
        verse=block.lyric_verse or 1,
        start=block.start,
        until=(
            next_block.start
            if next_block and next_block.start is not None
            else duration
        )
        if block.role == "lyric"
        else Fraction(),
        hyphen=block.text.endswith("-"),
        duration=(block.duration or Fraction())
        if block.role == "lyric"
        else Fraction(),
    )
