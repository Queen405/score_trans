"""按歌词起拍和音符位置排字。测量与实际绘制共用文字布局。"""

from __future__ import annotations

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
from .text_metrics import lyric_text_box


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


def _verse_baseline(
    style: PublicationStyle,
    y: float,
    verse_top: float,
    lyric_lane_bottom: float,
    event_bottom: float,
    *,
    first_verse: bool,
) -> float:
    if first_verse:
        lyric_gap = style.text_lyric_clearance
        absolute_gap = style.lyric_baseline_clearance is not None
    else:
        absolute_gap = style.lyric_verse_gap is not None
        lyric_gap = (
            style.text_lane_gap
            if style.lyric_verse_gap is None
            else style.lyric_verse_gap
        )
    baseline_clearance = (
        style.text_lane_clearance
        if style.lyric_baseline_clearance is None
        else style.lyric_baseline_clearance
    )
    baseline = max(
        y + style.base_staff_height + baseline_clearance,
        y
        + max(
            lyric_lane_bottom,
            event_bottom,
        )
        + (0.0 if absolute_gap else lyric_gap)
        - verse_top,
    )
    if absolute_gap:
        baseline += lyric_gap

    return baseline


def _measure_event_bottom(
    measure: Measure,
    style: PublicationStyle,
    pitch_overrides: _PitchOverrides | None,
) -> float:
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
) -> list[TextLayout]:
    blocks = _measure_text_blocks(measure)
    if not (blocks or measure.ranges or measure_chord_blocks(measure)):
        return []

    event_bottom = _measure_event_bottom(measure, style, pitch_overrides)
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
    verse_baselines: dict[int, float] = {}
    lyric_lane_bottom = event_bottom
    blocks.sort(
        key=lambda block: (
            0 if block.role == "lyric" else 1,
            (block.lyric_verse or 1) if block.role == "lyric" else 0,
            block.start or Fraction(0),
        )
    )

    # 每段歌词共用同一份音符下边界，段间只需推进上一段文字的下边界。
    lyric_bottom = (
        _measure_lyric_event_bottom(measure, style, pitch_overrides=pitch_overrides)
        if any(b.role == "lyric" for b in blocks)
        else event_bottom
    )
    for index, block in enumerate(blocks):
        next_block = None
        font_size = block.font_size or (
            style.lyric_size if block.role == "lyric" else style.annotation_size
        )
        ink_left, ink_top, ink_right, ink_bottom = font_registry().ink_bounds(
            block.text, font_size, 500
        )
        advance = font_registry().measure(block.text, font_size, 500)
        if block.start is not None and block.start in time_positions:
            center_x = time_positions[block.start]
        elif block.start is not None and event_spans:
            center_x = _lookup_event_x(event_spans, block.start)
        else:
            center_x = x + width / 2
        if block.role == "lyric":
            verse = block.lyric_verse or 1
            if verse not in verse_baselines:
                baseline = _verse_baseline(
                    style,
                    y,
                    ink_top,
                    lyric_lane_bottom,
                    lyric_bottom,
                    first_verse=not verse_baselines,
                )
                verse_baselines[verse] = baseline
            else:
                baseline = verse_baselines[verse]
        else:
            baseline = max(
                y + style.base_staff_height + style.text_lane_clearance,
                y + previous_bottom + style.text_lane_gap - ink_top,
            )
        if block.role == "lyric":
            next_block = _following_lyric(blocks, index)
            melisma = _is_melisma(block, next_block)
            lyric_box = lyric_text_box(block.text, font_size, melisma=melisma)
            center_x = max(
                x - lyric_box.left,
                min(x + width - lyric_box.right, center_x),
            )
            bbox = BBox(
                center_x + lyric_box.left,
                baseline + ink_top,
                lyric_box.width,
                ink_bottom - ink_top,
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
        else:
            lyric_lane_bottom = max(lyric_lane_bottom, bbox.y + bbox.height - y)
    layouts.extend(
        measure_chord_layouts(
            measure,
            ChordBandContext(x, width, y, style, time_positions, pitch_overrides),
        )
    )
    return layouts


def _measure_lyric_event_bottom(
    measure: Measure,
    style: PublicationStyle,
    *,
    pitch_overrides: _PitchOverrides | None = None,
) -> float:
    return max(
        (
            style.event_baseline
            + measure_event_ink(
                replace(event, lyric=None, lyrics={}),
                style,
                pitch_rows=_event_pitch_override(pitch_overrides, event),
            ).bottom
            for event in measure.events
            if event.kind == "note" and (event.lyric or event.lyrics)
        ),
        default=style.event_baseline,
    )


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
        block.text.removesuffix("-")
        if block.role == "lyric" and len(block.text) > 1
        else block.text,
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
    )
