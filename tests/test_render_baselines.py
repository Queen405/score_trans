from __future__ import annotations

from itertools import pairwise

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.models.render.layout import (
    A4_UNITS_PER_MM,
    CSS_PX_PER_MM,
)
from score_trans.services.render import (
    A4LayoutOptions,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_scores_a4_pages,
)

from tests.fixtures.render_helpers import (
    _baseline_deltas,
    _primary_note_baselines,
    _root,
    _translate,
    _vertical_pitch_score,
)


@pytest.mark.parametrize("count", [4, 6])
@pytest.mark.parametrize("balanced", [False, True])
@pytest.mark.parametrize(
    ("setting", "low", "text"),
    [
        ("system_gap_percent", 40, "1=C\n4/4\n" + "1 2 3 4 |\n" * 40),
        (
            "part_gap_percent",
            75,
            '// @part 1 name="Piano"\n1=C\n4/4\n1 2 3 4 |\n'
            '// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |',
        ),
        ("voice_gap_percent", 80, "1=C\n4/4\n1 2 3 4 & 5 6 7 1 |"),
    ],
)
def test_fixed_layout_gap_adjustments_move_actual_svg_baselines(
    count: int, setting: str, low: int, text: str, balanced: bool
) -> None:
    def gap(value: int) -> float:
        layout = A4LayoutOptions(
            measures_per_system=count, balance_systems=balanced, **{setting: value}
        )
        page = render_scores_a4_pages(
            [part.score for part in parse_jianpu_parts(text)], layout=layout
        )[0]
        rows = sorted(
            {
                _translate(node)[1]
                for node in _root(page.svg).iter()
                if node.get("class") == "note"
            }
        )
        return (rows[1] - rows[0]) * layout.content_scale

    delta = gap(low + 25) - gap(low)
    if balanced and setting == "system_gap_percent":
        assert delta >= A4_UNITS_PER_MM * 0.25 - 0.004
    else:
        assert delta == pytest.approx(A4_UNITS_PER_MM, abs=0.004)


@pytest.mark.parametrize("count", [0, 4])
@pytest.mark.parametrize("scale", [25, 65, 100, 150])
@pytest.mark.parametrize(
    ("setting", "body", "upper", "lower"),
    [
        ("system_gap_px", "1 2 3 4 |\n" * 48, "note", "next-note-row"),
        (
            "part_gap_px",
            '1 2 3 4 |\n// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |',
            "note",
            "next-note-row",
        ),
        ("voice_gap_px", "1 2 3 4 & 5 6 7 1 |", "note", "next-note-row"),
        (
            "lyric_line_gap_px",
            "1 2 3 4 |\n/L: q春 q风 q细 q雨 & q明 q月 q清 q风/",
            "lyric",
            "second-verse",
        ),
        ("lyric_note_gap_px", "1 2 3 4 |\n/L: q春 q风 q细 q雨/", "note", "lyric"),
    ],
)
def test_pixel_gaps_scale_with_score_ink(
    count: int, scale: int, setting: str, body: str, upper: str, lower: str
) -> None:
    source = "1=C\n4/4\n" + body
    if setting == "part_gap_px":
        source = '// @part 1 name="Piano"\n' + source
    scores = [part.score for part in parse_jianpu_parts(source)]

    def distance(value: int) -> float:
        options = A4LayoutOptions(
            content_scale_percent=scale,
            measures_per_system=count,
            balance_systems=False,
            **{setting: value},
        )
        root = _root(render_scores_a4_pages(scores, layout=options)[0].svg)
        notes = sorted(
            {_translate(node)[1] for node in root.iter() if node.get("class") == "note"}
        )
        lyrics = {
            node.get("aria-label"): _translate(node)[1]
            for node in root.iter()
            if node.get("class") == "lyric"
        }
        rows = {"note": notes[0]}
        if lower == "next-note-row":
            rows[lower] = notes[1]
        else:
            rows["lyric"] = lyrics["春"]
            if lower == "second-verse":
                rows[lower] = lyrics["明"]
        return (rows[lower] - rows[upper]) * options.content_scale

    delta_px = (distance(4) - distance(0)) * CSS_PX_PER_MM / A4_UNITS_PER_MM
    assert delta_px == pytest.approx(4 * scale / 100, abs=0.05)


@pytest.mark.parametrize("measures_per_system", [0, 4])
def test_minimum_system_gap_stays_compact_with_page_balancing(
    measures_per_system: int,
) -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + "1 2 3 4 | " * 24)

    def baselines(balance: bool) -> list[float]:
        pages = render_scores_a4_pages(
            [score],
            layout=A4LayoutOptions(
                measures_per_system=measures_per_system,
                system_gap_px=0,
                balance_systems=balance,
            ),
        )
        return sorted(
            {
                _translate(node)[1]
                for node in _root(pages[0].svg).iter()
                if node.get("class") == "note"
            }
        )

    balanced = baselines(True)
    assert len(balanced) >= 3
    assert balanced == baselines(False)
    assert max(right - left for left, right in pairwise(balanced)) <= 100


@pytest.mark.parametrize("measures_per_system", [0, 4])
def test_zero_piano_part_gap_packs_the_two_staves_around_their_ink(
    measures_per_system: int,
) -> None:
    parts = parse_jianpu_parts(
        '// @part 1 name="Piano"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |'
    )
    page = render_scores_a4_pages(
        [part.score for part in parts],
        layout=A4LayoutOptions(
            measures_per_system=measures_per_system,
            part_gap_px=0,
            system_gap_px=0,
        ),
    )[0]
    rows = sorted(
        {
            _translate(node)[1]
            for node in _root(page.svg).iter()
            if node.get("class") == "note"
        }
    )
    assert len(rows) == 2
    assert 25 < rows[1] - rows[0] < 60


@pytest.mark.parametrize(
    ("setting", "values"),
    [
        ("short_note_gap_percent", [20, 40, 100, 180]),
        ("beat_gap_percent", [0, 50, 100, 150, 200]),
    ],
)
def test_fixed_layout_rhythm_controls_use_their_range_on_mixed_subdivisions(
    setting: str, values: list[int]
) -> None:
    def drawing(content: str, value: int) -> str:
        score = parse_jianpu_score("1=C\n4/4\n" + content * 8)
        options = A4LayoutOptions(measures_per_system=4, **{setting: value})
        page = render_scores_a4_pages([score], layout=options)[0]
        return _root(page.svg).attrib["data-layout-drawing"]

    assert len({drawing("q1 q2 3 q4 q5 6 |\n", value) for value in values}) == len(
        values
    )
    expected = len(values) if setting == "beat_gap_percent" else 1
    assert (
        len({drawing("q1 q2 q3 q4 q5 q6 q7 q1' |\n", value) for value in values})
        == expected
    )


def test_sparse_fixed_page_reports_footer_guides_without_changing_the_drawing() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    roots = [
        _root(
            render_scores_a4_pages(
                [score],
                layout=A4LayoutOptions(
                    measures_per_system=4, footer_protection_mm=value
                ),
            )[0].svg
        )
        for value in (2, 20)
    ]
    assert roots[0].get("data-layout-drawing") == roots[1].get("data-layout-drawing")
    assert roots[0].get("data-layout-margin-y") == roots[1].get("data-layout-margin-y")
    assert float(roots[0].attrib["data-layout-footer-y"]) > float(
        roots[1].attrib["data-layout-footer-y"]
    )
    assert "systems" not in roots[0].attrib["data-layout-features"].split()


@pytest.mark.parametrize("header_gap_mm", [0, 8.5])
def test_a4_header_gap_uses_each_rendered_pages_header_height(
    header_gap_mm: float,
) -> None:
    title = "很长的谱面标题" * 16
    score = parse_jianpu_score(f"title={title}\n1=C\n4/4\n" + "1 2 3 4 |\n" * 72)
    pages = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(measures_per_system=4, header_gap_mm=header_gap_mm),
    )
    assert len(pages) > 1
    roots = [_root(page.svg) for page in pages]
    bounds = [
        (
            float(root.attrib["data-layout-header-bottom-y"]),
            float(root.attrib["data-layout-first-system-top-y"]),
        )
        for root in roots
    ]
    assert bounds[0][0] > bounds[1][0]
    for top, bottom in bounds:
        assert bottom - top == pytest.approx(header_gap_mm * A4_UNITS_PER_MM, abs=0.002)


@pytest.mark.parametrize("fit_content_height", [False, True])
def test_fixed_mode_primary_baselines_use_pairwise_safe_distances(
    fit_content_height: bool,
) -> None:
    style = PublicationStyle(measures_per_system=4)
    pages = PublicationRenderer(style).render_scores(
        [_vertical_pitch_score()], fit_content_height=fit_content_height
    )

    assert len(pages) == 1
    deltas = _baseline_deltas(_primary_note_baselines(pages[0]))
    assert len(deltas) == 3
    assert all(delta >= style.note_size * 1.8 - 1e-6 for delta in deltas)
    assert max(deltas) > min(deltas)
    assert not pages[0].scene.geometry_issues


def test_fixed_mode_height_packing_keeps_every_note_and_respects_page_bounds() -> None:
    score = _vertical_pitch_score()
    for height in (600, 650):
        pages = PublicationRenderer(
            PublicationStyle(page_height=height, measures_per_system=4)
        ).render_scores([score])
        assert len(pages) == 2
        assert sum(len(_primary_note_baselines(page)) for page in pages) == 4
        for page in pages:
            values = _primary_note_baselines(page)
            assert values == sorted(values)
            assert not any(
                issue["kind"] == "page-overflow" for issue in page.scene.geometry_issues
            )
