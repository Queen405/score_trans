from __future__ import annotations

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
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_text_layout,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_scores_a4_pages
from score_trans.services.render.publication_style import _a4_renderer
from score_trans.services.render.options import RenderOptions

from tests.fixtures.render_helpers import (
    _baseline_deltas,
    _primary_note_baselines,
    _root,
    _translate,
    _vertical_pitch_score,
)


@pytest.mark.parametrize("count", [0, 4])
@pytest.mark.parametrize("balanced", [False, True])
@pytest.mark.parametrize("manual_break", [False, True])
def test_minimum_page_count_fills_earliest_page(
    count: int, balanced: bool, manual_break: bool
) -> None:
    score = _vertical_pitch_score()
    score.measures[2].new_page = manual_break
    pages = PublicationRenderer(
        PublicationStyle(
            page_height=650, measures_per_system=count, balance_systems=balanced
        )
    ).render_scores([score])

    assert [len(_primary_note_baselines(page)) for page in pages] == (
        [2, 2] if manual_break else [3, 1]
    )
    assert not any(
        issue["kind"] == "page-overflow"
        for page in pages
        for issue in page.scene.geometry_issues
    )


def test_fixed_mode_multi_part_reference_baselines_share_document_pitch() -> None:
    melody = _vertical_pitch_score()
    melody.part_index, melody.part_count, melody.part_name = 0, 2, "Voice"
    accompaniment = JianpuScore(
        part_index=1,
        part_count=2,
        part_name="Piano",
        measures=[
            Measure(
                str(index + 1),
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(5)],
                    )
                ],
                new_system=index > 0,
            )
            for index in range(4)
        ],
    )

    page = PublicationRenderer(PublicationStyle(measures_per_system=4)).render_scores(
        [melody, accompaniment]
    )[0]

    deltas = _baseline_deltas(_primary_note_baselines(page, part_index=0))
    assert len(deltas) == 3
    assert all(delta > 0 for delta in deltas)
    assert max(deltas) > min(deltas)


@pytest.mark.parametrize("percent", [25, 65, 100, 150])
def test_a4_page_geometry_controls_use_physical_millimetres(percent: int) -> None:
    score = parse_jianpu_score("title=Page Geometry\n1=C\n4/4\n1 2 3 4 |")
    units_per_mm = 1240 / 210
    layout = A4LayoutOptions(
        content_scale_percent=percent,
        margin_top_mm=20,
        margin_bottom_mm=10,
        margin_left_mm=15,
        margin_right_mm=20,
        header_gap_mm=8,
        footer_protection_mm=3,
    )

    page = render_scores_a4_pages([score], layout=layout)[0]
    root = _root(page.svg)
    terminal_lines = [
        node
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]
    title = next(
        node for node in root.iter() if node.attrib.get("class") == "score-title"
    )

    assert (
        max(float(node.attrib["x1"]) for node in terminal_lines) * layout.content_scale
        > 15 * units_per_mm
    )
    assert _translate(title)[1] == pytest.approx(
        20 * units_per_mm / layout.content_scale + 26, abs=0.001
    )

    low_header = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=percent, header_gap_mm=2)
    )[0]
    high_header = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=percent, header_gap_mm=10)
    )[0]

    def first_note_y(page) -> float:
        return _translate(
            next(
                node
                for node in _root(page.svg).iter()
                if node.attrib.get("class") == "note"
            )
        )[1]

    assert first_note_y(high_header) - first_note_y(low_header) == pytest.approx(
        8 * units_per_mm / 0.88, abs=0.001
    )


@pytest.mark.parametrize("percent", [25, 50, 100, 150])
def test_a4_typography_controls_scale_independent_text_roles(percent: int) -> None:
    score = parse_jianpu_score(
        "title=Typography\n1=C\n4/4\n1 2 3 4 |",
    )
    score.measures[0].events[0].lyric = "word"
    score.measures[0].events[0].dynamic = "mf"
    layout = A4LayoutOptions(
        content_scale_percent=percent,
        note_size_percent=120,
        lyric_size_percent=80,
        title_size_percent=130,
        annotation_size_percent=110,
    )

    page = render_scores_a4_pages([score], layout=layout)[0]
    root = _root(page.svg)

    def font_size(class_name: str) -> float:
        node = next(
            node
            for node in root.iter()
            if class_name in node.attrib.get("class", "").split()
        )
        return float(node.attrib["data-font-size"])

    scale = percent * 0.88 / 100
    assert font_size("note") == pytest.approx(
        PublicationStyle().note_size * 1.2 * scale
    )
    assert (
        next(node for node in root.iter() if node.attrib.get("class") == "note").get(
            "data-font-weight"
        )
        == "700"
    )
    assert font_size("lyric") == pytest.approx(
        PublicationStyle().lyric_size * 0.8 * scale
    )
    assert font_size("score-title") == pytest.approx(65 * scale)
    assert font_size("dynamic") == pytest.approx(16.5 * 1.8 * scale)
    assert font_size("measure-no") == pytest.approx(16.5 * scale)

    default_title = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=percent)
    )[0]
    smaller_title = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(content_scale_percent=percent, title_size_percent=60),
    )[0]
    larger_title = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(content_scale_percent=percent, title_size_percent=160),
    )[0]

    def first_note_y(page) -> float:
        return _translate(
            next(
                node
                for node in _root(page.svg).iter()
                if node.attrib.get("class") == "note"
            )
        )[1]

    assert first_note_y(larger_title) > first_note_y(page)
    assert first_note_y(default_title) == pytest.approx(first_note_y(smaller_title))


def test_lyric_note_and_lyric_line_gaps_are_independent() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
        text_blocks=[
            TextBlock(
                "first",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(4),
                lyric_verse=1,
            ),
            TextBlock(
                "second",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(4),
                lyric_verse=2,
            ),
        ],
    )
    style = PublicationStyle()
    default = _measure_text_layout(measure, 0, 300, 0, style)
    note_gap = _measure_text_layout(
        measure,
        0,
        300,
        0,
        replace(style, lyric_clearance=style.lyric_clearance * 1.5),
    )
    line_gap = _measure_text_layout(
        measure,
        0,
        300,
        0,
        replace(style, lyric_verse_clearance=style.lyric_verse_clearance * 1.5),
    )

    assert note_gap[0].bbox.y > default[0].bbox.y
    assert note_gap[1].bbox.y - note_gap[0].bbox.y == pytest.approx(
        default[1].bbox.y - default[0].bbox.y
    )
    assert line_gap[0].bbox.y == pytest.approx(default[0].bbox.y)
    assert line_gap[1].bbox.y - line_gap[0].bbox.y > (
        default[1].bbox.y - default[0].bbox.y
    )


def test_annotation_lane_spacing_does_not_follow_lyric_controls() -> None:
    default = _a4_renderer(RenderOptions(), A4LayoutOptions())
    changed = _a4_renderer(
        RenderOptions(),
        A4LayoutOptions(lyric_line_gap_percent=130, lyric_note_gap_percent=130),
    )

    assert changed.style.lyric_clearance > default.style.lyric_clearance
    assert changed.style.lyric_verse_clearance > default.style.lyric_verse_clearance
    assert changed.style.text_lane_gap == default.style.text_lane_gap
    assert changed.style.text_lane_clearance == default.style.text_lane_clearance
