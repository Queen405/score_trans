from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from itertools import combinations

import pytest

from score_trans.models.common.errors import RenderError
from score_trans.domain.voices import lane_key
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,
    _Cell,
    _System,
    _SystemVerticalMetrics,
    _boundary_penalties,
    _break_systems,
    _build_cells,
    _fixed_page_pitches,
    _fixed_pair_pitch,
    _optimal_system_ends,
    _page_system_gap,
    _page_system_positions,
    _paginate,
    _paginate_fixed,
    _pagination_bottom,
    _rebalance_section_tails,
    _solve_fixed_pagination,
)
from score_trans.services.render.engraving.style import PublicationStyle


def _cells(widths: list[float]) -> list[_Cell]:
    return [_Cell(i, [], width) for i, width in enumerate(widths)]


def test_dynamic_program_matches_exhaustive_partition_cost() -> None:
    style = PublicationStyle(page_width=664)  # 500 units of content
    widths = [210, 110, 180, 130, 250, 120, 170]
    cells = _cells(widths)

    def cost(ends: list[int]) -> float:
        total = 0.0
        start = 0
        for end in ends:
            ratio = sum(widths[start:end]) / style.content_width
            if ratio > style.max_system_overflow_ratio and end - start > 1:
                return float("inf")
            if end != len(cells) or ratio >= style.last_line_fill_threshold:
                total += abs(1 - ratio) ** 3 * 1000
            if end - start == 1 and ratio < 0.6:
                total += style.singleton_system_penalty
            start = end
        return total

    all_costs = [
        cost([*cuts, len(cells)])
        for size in range(len(cells))
        for cuts in combinations(range(1, len(cells)), size)
    ]
    ends = _optimal_system_ends(cells, style)
    assert cost(ends) == pytest.approx(min(all_costs))
    assert ends == _optimal_system_ends(cells, style)


def test_forced_breaks_override_optimization() -> None:
    cells = _cells([100] * 7)
    cells[2].forced_system = True
    cells[5].forced_page = True
    ends = _optimal_system_ends(cells, PublicationStyle())
    assert 2 in ends and 5 in ends
    assert ends[-1] == 7


@pytest.mark.parametrize("kind", ["slur", "tie", "slide"])
def test_span_penalty_persists_until_stop_and_reopens(kind: str) -> None:
    style = PublicationStyle()
    events = [Event("note", Fraction(1), [JianpuPitch(1)]) for _ in range(5)]
    setattr(events[0], f"{kind}_start", True)
    setattr(events[2], f"{kind}_stop", True)
    setattr(events[2], f"{kind}_start", True)
    setattr(events[4], f"{kind}_stop", True)
    cells = [
        _Cell(i, [Measure(str(i), events=[event])], 150)
        for i, event in enumerate(events)
    ]
    penalties = _boundary_penalties(cells, style)
    penalty = style.slur_break_penalty if kind == "slur" else style.tie_break_penalty
    assert penalties == [0, penalty, penalty, penalty, penalty, 0]


def test_closed_span_and_lyric_punctuation_do_not_penalize_boundary() -> None:
    first = Event("note", Fraction(1), [JianpuPitch(1)], slur_start=True, lyric="一")
    last = Event("note", Fraction(1), [JianpuPitch(2)], slur_stop=True, lyric="句。")
    cell = _Cell(0, [Measure("1", events=[first, last])], 150)
    assert _boundary_penalties([cell], PublicationStyle()) == [0, 0]


def test_footer_limit_cannot_be_erased_by_tolerance() -> None:
    style = PublicationStyle()
    normal = _pagination_bottom(style)
    huge = _pagination_bottom(replace(style, pagination_bottom_allowance=10000))
    assert huge <= style.page_height - style.footer_reserved
    assert huge < style.page_height - 24 - style.footer_clearance
    assert normal <= huge


def test_paginated_systems_respect_footer_and_forced_pages() -> None:
    style = PublicationStyle(page_height=650)
    systems = [_System([], [], 110) for _ in range(9)]
    systems[4].force_page_before = True
    pages = _paginate(systems, style)
    assert [s for page in pages for s in page] == systems
    assert any(page[0] is systems[4] for page in pages)
    for index, page in enumerate(pages):
        header = (
            style.first_system_header_height
            if index == 0
            else style.continuation_system_header_height
        )
        bottom = style.margin_top + header + sum(s.height for s in page)
        bottom += (len(page) - 1) * style.system_gap
        assert bottom <= _pagination_bottom(style)


def test_no_title_uses_continuation_header_for_pagination() -> None:
    style = PublicationStyle(page_height=500)
    systems = [_System([], [], 140), _System([], [], 140)]
    assert len(_paginate(systems, style, show_title=False)) == 1
    assert len(_paginate(systems, style, show_title=True)) == 2


@pytest.mark.parametrize("balanced", [False, True])
def test_free_tail_balancing_preserves_page_count_and_original_page_break(
    balanced: bool,
) -> None:
    style = PublicationStyle(page_height=650, balance_systems=balanced)
    systems = [_System([], [], 110) for _ in range(10)]
    systems[5].force_page_before = True
    pages = _paginate(systems, style, show_title=False)

    assert [len(page) for page in pages] == [4, 1, 4, 1]
    _rebalance_section_tails(
        pages,
        style,
        show_title=False,
        fixed_pitch=None,
        compact=False,
        minimum_improvement=30.0,
    )

    assert [len(page) for page in pages] == [3, 2, 3, 2]
    assert pages[2][0] is systems[5]
    assert [s for page in pages for s in page] == systems


@pytest.mark.parametrize("balanced", [False, True])
def test_free_tail_balancing_considers_two_systems_above_old_gate(
    balanced: bool,
) -> None:
    style = PublicationStyle(page_height=850, balance_systems=balanced)
    systems = [_System([], [], height) for height in [105] * 5 + [125, 125]]
    pages = _paginate(systems, style, show_title=False)

    assert [len(page) for page in pages] == [5, 2]
    _rebalance_section_tails(
        pages,
        style,
        show_title=False,
        fixed_pitch=None,
        compact=False,
        minimum_improvement=30.0,
    )

    assert [len(page) for page in pages] == [4, 3]


def test_tail_balancing_does_not_move_the_largest_gap_to_previous_page() -> None:
    style = PublicationStyle(page_height=650)
    systems = [_System([], [], 140) for _ in range(5)]
    pages = _paginate(systems, style, show_title=False)

    assert [len(page) for page in pages] == [3, 2]
    _rebalance_section_tails(
        pages,
        style,
        show_title=False,
        fixed_pitch=None,
        compact=False,
        minimum_improvement=30.0,
    )

    assert [len(page) for page in pages] == [3, 2]


def test_rebalanced_pages_preserve_measure_ranges_and_source_anchors() -> None:
    measures = [
        Measure(
            str(number),
            duration=Fraction(1),
            new_system=number > 1,
            source_page_index=0,
            events=[
                Event(
                    "note", Fraction(1), [JianpuPitch(1)], source_ids=[f"note-{number}"]
                )
            ],
        )
        for number in range(1, 10)
    ]
    renderer = PublicationRenderer(
        PublicationStyle(page_height=600, balance_systems=False)
    )
    pages = renderer.render_scores([JianpuScore(measures=measures)], show_title=False)

    ranges = [(1, 4), (5, 7), (8, 9)]
    assert len(pages) == len(ranges)
    for page, (start, end) in zip(pages, ranges, strict=True):
        [measure_range] = page.measure_ranges
        assert measure_range.source_page_index == 0
        assert (
            measure_range.start_measure_number,
            measure_range.end_measure_number,
        ) == (start, end)
        assert set(page.scene.source_boxes) == {
            f"note-{number}" for number in range(start, end + 1)
        }
        assert not page.scene.geometry_issues
    assert all(
        left.playback_end_tick == right.playback_start_tick
        for left, right in zip(pages, pages[1:])
    )


@pytest.mark.parametrize("balanced", [False, True])
def test_fixed_tail_balances_using_drawn_positions_and_first_page_header(
    balanced: bool,
) -> None:
    style = PublicationStyle(
        page_height=650,
        title_block_height=60,
        measures_per_system=4,
        balance_systems=balanced,
    )
    pitch = style.base_staff_height + style.system_gap
    systems = [_measured_system(40, 55) for _ in range(6)]
    pages = [systems[:2], systems[2:]]

    _rebalance_section_tails(
        pages,
        style,
        show_title=True,
        fixed_pitch=pitch,
        compact=False,
        minimum_improvement=30.0,
    )

    assert [len(page) for page in pages] == [3, 3]
    for index, page in enumerate(pages):
        positions, bottom = _page_system_positions(
            page,
            style,
            page_index=index,
            page_count=len(pages),
            show_title=True,
            fixed_pitch=pitch,
        )
        assert len(positions) == 3
        assert bottom <= _pagination_bottom(style)
        if not balanced:
            assert positions[1] - positions[0] == pytest.approx(
                _fixed_pair_pitch(page[0], page[1], style, pitch)
            )


def test_oversized_system_fails_instead_of_overflowing_footer() -> None:
    with pytest.raises(RenderError, match="超出页面"):
        _paginate([_System([], [], 2000)], PublicationStyle())


@pytest.mark.parametrize("count", [3, 4, 5])
def test_fixed_system_shares_columns_with_short_rows(
    count: int,
) -> None:
    style = PublicationStyle(page_width=664, measures_per_system=count)
    cells = _cells([100] * (count + 2))

    systems = _break_systems(cells, style, 1)

    assert [len(system.cells) for system in systems] == [count, 2]
    column_width = style.content_width / count
    assert systems[0].widths == pytest.approx([column_width] * count)
    assert systems[1].widths == pytest.approx([column_width] * 2)


def test_fixed_system_honors_forced_breaks_without_rejustifying_short_row() -> None:
    style = PublicationStyle(page_width=664, measures_per_system=4)
    cells = _cells([100] * 9)
    cells[2].forced_system = True
    cells[6].forced_page = True

    systems = _break_systems(cells, style, 1)

    assert [len(system.cells) for system in systems] == [2, 4, 3]
    assert systems[2].force_page_before is True
    assert systems[0].widths == pytest.approx([125, 125])
    assert systems[1].widths == pytest.approx([125] * 4)
    assert systems[2].widths == pytest.approx([125] * 3)


def test_fixed_system_reduces_count_to_preserve_hard_width() -> None:
    style = PublicationStyle(page_width=664, measures_per_system=4)
    cells = _cells([130] * 8)

    systems = _break_systems(cells, style, 1)

    assert [len(system.cells) for system in systems] == [3, 3, 2]
    assert all(width >= 130 for system in systems for width in system.widths)
    assert all(sum(system.widths) <= style.content_width + 1e-6 for system in systems)


def test_fixed_system_gives_dense_measure_more_elastic_space() -> None:
    style = PublicationStyle(page_width=664, measures_per_system=4)

    systems = _break_systems(_cells([100, 200, 100]), style, 1)

    assert len(systems) == 1
    left, dense, right = systems[0].widths
    assert left == pytest.approx(right)
    assert dense >= 2 * left
    assert left + dense + right <= style.content_width


def test_single_measure_wider_than_page_reports_infeasible_layout() -> None:
    style = PublicationStyle(page_width=664, measures_per_system=4)
    with pytest.raises(RenderError, match="第 1 小节.*超出页面"):
        _break_systems(_cells([1000, 100]), style, 1)


def test_nonlast_page_distributes_slack_evenly_between_systems() -> None:
    style = PublicationStyle(page_height=650)
    systems = [_System([], [], 110) for _ in range(3)]

    gap = _page_system_gap(
        systems,
        style,
        page_index=0,
        page_count=2,
        show_title=True,
        fit_content_height=False,
    )

    used = style.margin_top + style.first_system_header_height + 3 * 110
    used += 2 * style.system_gap
    per_gap_slack = max(0.0, _pagination_bottom(style) - used) / 2
    assert style.system_gap < gap < style.system_gap + per_gap_slack
    exact = replace(style, balance_systems=False)
    assert (
        _page_system_gap(
            systems,
            exact,
            page_index=0,
            page_count=2,
            show_title=True,
            fit_content_height=False,
        )
        == exact.system_gap
    )


def test_sparse_page_does_not_expand_two_systems_across_the_entire_page() -> None:
    style = PublicationStyle(page_height=2000)
    systems = [_System([], [], 100) for _ in range(2)]

    gap = _page_system_gap(
        systems,
        style,
        page_index=0,
        page_count=2,
        show_title=True,
        fit_content_height=False,
    )

    assert gap == pytest.approx(style.system_gap)


def test_last_single_and_content_fit_pages_keep_natural_gap() -> None:
    style = PublicationStyle(page_height=650)
    systems = [_System([], [], 100) for _ in range(2)]
    for kwargs in (
        dict(page_index=1, page_count=2, show_title=True, fit_content_height=False),
        dict(page_index=0, page_count=1, show_title=True, fit_content_height=True),
    ):
        assert _page_system_gap(systems, style, **kwargs) == style.system_gap
    assert (
        _page_system_gap(
            systems[:1],
            style,
            page_index=0,
            page_count=2,
            show_title=True,
            fit_content_height=False,
        )
        == style.system_gap
    )


def test_page_gap_uses_continuation_header_without_title() -> None:
    style = PublicationStyle(page_height=650)
    systems = [_System([], [], 100) for _ in range(2)]

    gap = _page_system_gap(
        systems,
        style,
        page_index=0,
        page_count=2,
        show_title=False,
        fit_content_height=False,
    )

    used = style.margin_top + style.continuation_system_header_height + 200
    used += style.system_gap
    # Two-system pages stay natural; spreading a short excerpt across the
    # whole page makes it harder to relate systems at a glance.
    expected = style.system_gap
    assert gap == pytest.approx(expected)


def _measured_system(above: float, below: float) -> _System:
    return _System(
        [],
        [],
        above + below,
        vertical=_SystemVerticalMetrics(above, above, below),
    )


def test_fixed_base_pitch_covers_every_same_page_pair_and_stays_stable() -> None:
    style = PublicationStyle(page_height=650, measures_per_system=4)
    systems = [
        _measured_system(40, 60),
        _measured_system(55, 75),
        _measured_system(35, 50),
        _measured_system(45, 65),
    ]

    base_pitch, pages, _ = _solve_fixed_pagination(systems, style, show_title=True)

    assert base_pitch >= style.base_staff_height + style.system_gap
    for page in pages:
        for left, right in zip(page, page[1:], strict=False):
            required = left.vertical.below + style.system_gap + right.vertical.above
            assert _fixed_pair_pitch(left, right, style, base_pitch) + 1e-6 >= required
    repaginated = _paginate_fixed(systems, style, base_pitch, show_title=True)
    assert [[id(system) for system in page] for page in repaginated] == [
        [id(system) for system in page] for page in pages
    ]


def test_fixed_sparse_page_gap_stays_the_same_with_extra_page_space() -> None:
    style = PublicationStyle(page_height=1000, measures_per_system=5)
    systems = [_measured_system(40, 50), _measured_system(40, 50)]
    assert _fixed_page_pitches(systems, style, 100) == [102]
    assert _fixed_page_pitches(systems, replace(style, page_height=2000), 100) == [102]
    assert _fixed_page_pitches(systems[:1], style, 100) == []


def test_fixed_page_pitches_use_pairwise_envelopes() -> None:
    style = PublicationStyle(page_height=2000, measures_per_system=5)
    systems = [
        _measured_system(40, 50),
        _measured_system(100, 180),
        _measured_system(40, 50),
    ]

    pitches = _fixed_page_pitches(systems, style, 100.0)

    assert len(pitches) == 2
    assert pitches[0] == pytest.approx(162.0)
    assert pitches[1] == pytest.approx(232.0)


def test_fixed_pagination_honors_forced_page_before() -> None:
    style = PublicationStyle(measures_per_system=4)
    systems = [_measured_system(40, 50) for _ in range(4)]
    systems[2].force_page_before = True

    pages = _paginate_fixed(systems, style, 100)

    assert len(pages) == 2
    assert pages[1][0] is systems[2]


def test_fixed_vertical_envelope_covers_spanner_continuing_through_middle_row() -> None:
    style = PublicationStyle(measures_per_system=4)
    score = JianpuScore(
        measures=[
            Measure(
                "1",
                events=[Event("note", Fraction(1), [JianpuPitch(1)], slur_start=True)],
            ),
            Measure(
                "2",
                events=[Event("note", Fraction(1), [JianpuPitch(2)])],
                new_system=True,
            ),
            Measure(
                "3",
                events=[Event("note", Fraction(1), [JianpuPitch(3)], slur_stop=True)],
                new_system=True,
            ),
        ]
    )

    systems = _break_systems(_build_cells([[score]], style), style, 1)

    assert (0, "slur") in systems[1].continuing_spanners
    assert systems[1].vertical is not None
    assert systems[1].vertical.above >= (
        20 + max(30.0, style.slur_height) + style.spanner_base_clearance
    )


def test_fixed_reference_baseline_uses_first_visible_lane() -> None:
    style = PublicationStyle(measures_per_system=4)
    first = Measure(
        "1",
        duration=Fraction(1),
        events=[
            Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(0), voice="1"),
            Event("note", Fraction(1), [JianpuPitch(3)], start=Fraction(0), voice="2"),
        ],
    )
    second_event = Event(
        "note", Fraction(1), [JianpuPitch(5)], start=Fraction(0), voice="2"
    )
    second = Measure("2", duration=Fraction(1), events=[second_event], new_system=True)
    score = JianpuScore(measures=[first, second])

    systems = _break_systems(_build_cells([[score]], style), style, 1)
    system = systems[1]
    part = system.parts[0]

    assert system.vertical is not None
    assert system.vertical.baseline_offset == pytest.approx(
        system.top_reserve
        + part.offset
        + style.event_baseline
        + part.lanes[lane_key(second_event)]
    )


def test_footer_protection_moves_the_music_bottom_limit_upward() -> None:
    style = PublicationStyle()
    protected = replace(style, footer_clearance=style.footer_clearance + 20)

    assert _pagination_bottom(protected) == pytest.approx(
        _pagination_bottom(style) - 20
    )
