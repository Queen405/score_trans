from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace
from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
)
from score_trans.services.render import (
    A4LayoutOptions,
)
from score_trans.services.render.engraving.cells import _build_cells  # noqa: E402
from score_trans.services.render.engraving.geometry import (
    measure_event_ink,  # noqa: E402
)
from score_trans.services.render.engraving.line_breaks import (  # noqa: E402
    _break_systems,
)
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_lyric_event_bottom,
    _measure_text_layout,
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
    render_scores_a4_pages,
    render_scores_page_svg,
)

from tests.fixtures.render_cases import (
    staccato_score,
)
from tests.fixtures.render_helpers import (
    _a4_svg_with_layout,
    _root,
    _scale,
    _translate,
)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("content_scale_percent", 24),
        ("content_scale_percent", 151),
        ("system_gap_percent", 19),
        ("system_gap_percent", 181),
        ("margin_left_mm", -1),
        ("margin_left_mm", 51),
        ("header_gap_mm", 31),
        ("footer_protection_mm", -1),
        ("note_size_percent", 69),
        ("lyric_size_percent", 151),
        ("title_size_percent", 161),
        ("annotation_size_percent", 59),
        ("part_gap_percent", -1),
        ("voice_gap_percent", 201),
        ("lyric_line_gap_percent", 49),
        ("lyric_note_gap_percent", 201),
        ("short_note_gap_percent", 19),
        ("short_note_gap_percent", 181),
        ("beat_gap_percent", -1),
        ("beat_gap_percent", 201),
    ),
)
def test_a4_layout_options_reject_out_of_range_values(
    field: str,
    value: int,
) -> None:
    with pytest.raises(ValueError, match=field):
        A4LayoutOptions(**{field: value})


@pytest.mark.parametrize(
    "field",
    (
        "content_scale_percent",
        "system_gap_percent",
        "short_note_gap_percent",
        "beat_gap_percent",
    ),
)
def test_a4_layout_options_reject_non_integer_values(field: str) -> None:
    with pytest.raises(TypeError, match=field):
        A4LayoutOptions(**{field: "100"})


def test_expanded_mixed_short_notes_with_wide_ink_stay_inside_measure() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(1)],
            lyric="很宽的歌词",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(2, accidental=Fraction(-1))],
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(3, accidental=Fraction(1))],
            start=Fraction(9, 4),
        ),
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(4)],
            lyric="另一段宽歌词",
            start=Fraction(5, 2),
        ),
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(5)],
            start=Fraction(9, 2),
        ),
    ]
    measure = Measure("1", duration=Fraction(13, 2), events=events)
    style = PublicationStyle(short_note_gap_scale=1.8)
    left, right = 20.0, 420.0

    positions = _event_positions(events, left, right, measure, style)

    for event, position in zip(events, positions, strict=True):
        box = measure_event_ink(event, style)
        assert position + box.left >= left - 1e-6
        assert position + box.right <= right + 1e-6


def test_system_gap_control_reduces_actual_distance_between_rows() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 |")
    score.measures[1].new_system = True

    standard, _ = _a4_svg_with_layout(score)
    compact, _ = _a4_svg_with_layout(score, system_gap_percent=20)

    def row_note_y(root: ET.Element) -> list[float]:
        content = next(
            node for node in root if node.attrib.get("class") == "publication-content"
        )
        scale = _scale(content)
        return sorted(
            {
                _translate(node)[1] * scale
                for node in content.iter()
                if node.attrib.get("class") == "note"
            }
        )

    standard_rows = row_note_y(standard)
    compact_rows = row_note_y(compact)
    assert len(standard_rows) == len(compact_rows) == 2
    assert compact_rows[1] - compact_rows[0] < standard_rows[1] - standard_rows[0]


def test_default_compact_layout_fits_more_music_on_each_a4_page() -> None:
    text = (
        "title=空间利用率\n1=C\n4/4\n"
        + " | ".join(["q1 q2 q3 q4 q5 q6 q7 q1" for _ in range(80)])
        + " |"
    )
    score = parse_jianpu_score(text)

    compact_pages = render_scores_a4_pages([score])
    standard_pages = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(
            content_scale_percent=100,
            system_gap_percent=100,
            short_note_gap_percent=100,
        ),
    )

    assert len(compact_pages) == 1
    assert len(standard_pages) == 2


def test_score_page_does_not_use_system_fonts() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    svg = render_scores_page_svg([score], page_width=1240, page_height=1754)

    assert "font-family=" not in svg
    assert "<path" in svg


def test_staccato_uses_a_distinct_bounded_vector_triangle() -> None:
    root = _root(render_score_svg(staccato_score()))
    staccato_nodes = [
        node for node in root.iter() if "staccato" in node.attrib.get("class", "")
    ]

    assert staccato_nodes
    triangle = next(
        node
        for node in root.iter()
        if node.tag.endswith("path")
        and "performance-mark-primitive" in node.attrib.get("class", "")
        and node.attrib.get("fill") == "#171717"
    )
    assert triangle.attrib["d"].count("L") == 2


def test_high_octave_staccato_keeps_octave_dot_and_mark_distinct() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, octave=1)],
        articulation="staccato",
        articulations=["staccato"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))

    octave_dot = next(
        node for node in root.iter() if node.attrib.get("class") == "octave-dot"
    )
    staccato = next(
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and "staccato" in node.attrib.get("class", "").split()
    )

    triangle = next(
        node
        for node in staccato.iter()
        if node.tag.endswith("path")
        and "performance-mark-primitive" in node.attrib.get("class", "")
    )
    assert "L" in triangle.attrib["d"]
    assert "cy" not in triangle.attrib
    assert float(octave_dot.attrib["cy"]) != float(staccato.attrib.get("cy", "nan"))


def test_system_height_grows_for_multiple_unpositioned_text_rows() -> None:
    plain = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
    )
    crowded = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
        text_blocks=[
            TextBlock("第一段", role="lyric"),
            TextBlock("第二段", role="lyric"),
            TextBlock("第三段", role="lyric"),
        ],
    )
    style = PublicationStyle()

    def height(measure: Measure) -> float:
        parts = [[JianpuScore(measures=[measure])]]
        return _break_systems(_build_cells(parts, style), style, 1)[0].height

    assert height(crowded) > height(plain)


def test_measure_text_layout_uses_text_start_for_horizontal_position() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        # 真实谱面的小节由事件铺满（休止符占位）；铺满后每个 start 都能
        # 归属到覆盖事件的实际 x 坐标。
        events=[
            Event(kind="note", duration=Fraction(1), pitches=[JianpuPitch(1)]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
        ],
        text_blocks=[
            TextBlock("左", role="expression", start=Fraction(0)),
            TextBlock("右", role="expression", start=Fraction(3)),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[measure])))
    texts = {
        node.attrib["aria-label"]: _translate(node)[0]
        for node in root.iter()
        if node.attrib.get("class") == "annotation"
        and node.attrib.get("aria-label") in {"左", "右"}
    }

    assert texts["左"] < texts["右"]


def test_legacy_and_timed_lyrics_share_baseline_below_note_attachments() -> None:
    legacy = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event(
                kind="note",
                duration=Fraction(1, 2),
                pitches=[JianpuPitch(3, octave=-1)],
                lyric="春",
            )
        ],
    )
    timed = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event(
                kind="note",
                duration=Fraction(1, 2),
                pitches=[JianpuPitch(3, octave=-1)],
                lyrics={1: "春"},
            )
        ],
        text_blocks=[
            TextBlock(
                "春",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(1, 2),
                lyric_verse=1,
            )
        ],
    )
    style = PublicationStyle()

    legacy_layout = _measure_text_layout(legacy, 0.0, 150.0, 0.0, style)
    timed_layout = _measure_text_layout(timed, 0.0, 150.0, 0.0, style)

    assert [layout.text for layout in legacy_layout] == ["春"]
    assert [layout.text for layout in timed_layout] == ["春"]
    assert legacy_layout[0].bbox.y == timed_layout[0].bbox.y
    assert _measure_lyric_event_bottom(legacy, style) == _measure_lyric_event_bottom(
        timed, style
    )
    note_bottom = (
        style.event_baseline
        + measure_event_ink(
            replace(legacy.events[0], lyric=None, lyrics={}), style
        ).bottom
    )
    assert legacy_layout[0].bbox.y >= note_bottom + style.text_lyric_clearance
