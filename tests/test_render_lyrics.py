from __future__ import annotations

from fractions import Fraction

from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
)
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_text_layout,
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _root,
    _translate,
)


def test_lyrics_align_with_quarter_note_positions() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(degree)],
            lyric=lyric,
            start=Fraction(index),
        )
        for index, (degree, lyric) in enumerate(
            [(1, "春"), (2, "眠"), (3, "觉"), (4, "晓")]
        )
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    assert [layout.text for layout in layouts] == ["春", "眠", "觉", "晓"]
    for layout, position in zip(layouts, positions, strict=True):
        center = layout.bbox.x + layout.bbox.width / 2
        assert abs(center - position) < 1.0


def test_edge_lyrics_align_with_eighth_notes_at_measure_edges() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(1)],
            lyric="春",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(2)],
            lyric="眠",
            start=Fraction(1, 2),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(3)],
            lyric="觉",
            start=Fraction(1),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(4)],
            lyric="晓",
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(5)],
            lyric="夜",
            start=Fraction(3),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(6)],
            lyric="雨",
            start=Fraction(7, 2),
        ),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    assert [layout.text for layout in layouts] == ["春", "眠", "觉", "晓", "夜", "雨"]
    first_center = layouts[0].bbox.x + layouts[0].bbox.width / 2
    last_center = layouts[-1].bbox.x + layouts[-1].bbox.width / 2
    assert abs(first_center - positions[0]) < 1.0
    assert abs(last_center - positions[-1]) < 1.0


def test_first_lyric_aligns_when_wide_lyric_pushes_first_note() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            lyric="春眠",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(2)],
            lyric="觉",
            start=Fraction(1),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(3)],
            lyric="晓",
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(4)],
            lyric="鸟",
            start=Fraction(3),
        ),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    # 中文歌词主体居中于被其宽度推动后的实际音符位置。
    first_center = layouts[0].bbox.x + layouts[0].bbox.width / 2
    assert abs(first_center - positions[0]) < 1.0
    assert first_center > clip_left

    # 端到端：渲染出的歌词节点 x 与首个音符节点 x 一致。
    root = _root(render_score_svg(JianpuScore(measures=[measure])))
    lyric_x = next(
        float(node.attrib["data-bbox"].split()[0])
        + float(node.attrib["data-bbox"].split()[2]) / 2
        for node in root.iter()
        if node.attrib.get("class") == "lyric"
        and node.attrib.get("aria-label") == "春眠"
    )
    note_xs = sorted(
        _translate(node)[0]
        for node in root.iter()
        if node.attrib.get("class") == "note"
    )
    assert note_xs
    assert abs(lyric_x - note_xs[0]) < 1.0


def test_measure_text_layout_falls_back_without_visual_events() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[],
        text_blocks=[TextBlock("词", role="lyric", start=Fraction(0))],
    )
    style = PublicationStyle()

    layouts = _measure_text_layout(measure, 0.0, 440.0, 0.0, style)

    assert [layout.text for layout in layouts] == ["词"]
    assert layouts[0].bbox.x >= style.barline_gutter
    assert layouts[0].bbox.x + layouts[0].bbox.width <= 440 - style.barline_gutter


def test_lyrics_are_centered_while_annotations_remain_centered() -> None:
    """普通歌词居中于音符，注解继续使用居中定位。"""
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            lyric="春",
            start=Fraction(index),
        )
        for index in range(2)
    ]
    measure = Measure(
        "1",
        duration=Fraction(2),
        events=events,
        text_blocks=[
            TextBlock("rit.", role="expression", start=Fraction(0)),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[measure])))

    lyric_nodes = [node for node in root.iter() if node.attrib.get("class") == "lyric"]
    annotation_nodes = [
        node
        for node in root.iter()
        if node.attrib.get("class") == "annotation"
        and node.attrib.get("aria-label") == "rit."
    ]
    note_nodes = [node for node in root.iter() if node.attrib.get("class") == "note"]
    assert lyric_nodes and annotation_nodes and note_nodes

    for lyric_node, note_node in zip(lyric_nodes, note_nodes, strict=True):
        lyric_box = [float(value) for value in lyric_node.attrib["data-bbox"].split()]
        lyric_x = lyric_box[0] + lyric_box[2] / 2
        note_x = _translate(note_node)[0]
        assert abs(lyric_x - note_x) < 1.0, (
            f"歌词 x={lyric_x:.1f} 应与音符 x={note_x:.1f} 对齐"
        )

    # 注解：transform 末段 translate(offset 0) 中 offset<0（居中偏移）。
    for ann_node in annotation_nodes:
        ann_x = _translate(ann_node)[0]
        # 注解的首个 translate x 也是音符 x，但末段 translate 有偏移
        assert ann_x > 0
