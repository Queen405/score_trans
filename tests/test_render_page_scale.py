from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.common.errors import RenderError
from score_trans.models.score import (
    Event,
    JianpuPitch,
    Measure,
)
from score_trans.services.render import (
    A4LayoutOptions,
    PublicationRenderService,
)
from score_trans.services.render.engraving.geometry import (
    measure_event_ink,  # noqa: E402
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_scores_a4_pages

from tests.fixtures.render_helpers import (
    _a4_svg_with_layout,
    _bbox,
    _intrinsic_measure_width,
    _physical_note_xs,
    _root,
    _scale,
)


def test_a4_content_scale_preserves_page_and_scales_render_metadata(
    tmp_path: Path,
) -> None:
    score = parse_jianpu_score("title=缩放测试\n1=C\n4/4\nq1 q2 q3 q4 |")
    score.measures[0].events[0].source_ids = ["s1:i10"]

    page = PublicationRenderService().render_scores_a4_svg_pages(
        [score],
        tmp_path / "scaled.svg",
        layout=A4LayoutOptions(
            content_scale_percent=67,
            system_gap_percent=100,
            short_note_gap_percent=100,
            break_beams_at_beat=False,
        ),
    )[0]
    root = _root(page.path.read_text(encoding="utf-8"))

    assert root.attrib["width"] == "1240"
    assert root.attrib["height"] == "1754"
    assert root.attrib["viewBox"] == "0 0 1240 1754"
    assert (
        root.attrib["data-layout-key"]
        == "s67:100:100:100:0:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    content = next(
        node for node in root if node.attrib.get("class") == "publication-content"
    )
    assert _scale(content) == pytest.approx(0.67 * 0.88)
    title = next(
        node for node in content.iter() if node.attrib.get("class") == "score-title"
    )
    assert float(title.attrib["data-font-size"]) == pytest.approx(33.5 * 0.88)
    note = next(
        node
        for node in content.iter()
        if "s1:i10" in node.attrib.get("data-source-ids", "")
    )
    note_bbox = _bbox(note)
    assert page.render_map_path is not None
    render_map = json.loads(page.render_map_path.read_text(encoding="utf-8"))
    render_map_bbox = render_map["anchors"][0]["bbox"]
    assert render_map_bbox["x"] <= note_bbox[0]
    assert render_map_bbox["y"] <= note_bbox[1] + 0.001
    assert (
        render_map_bbox["x"] + render_map_bbox["width"]
        >= note_bbox[0] + note_bbox[2] - 1e-6
    )
    assert (
        render_map_bbox["y"] + render_map_bbox["height"]
        >= note_bbox[1] + note_bbox[3] - 1e-6
    )
    assert note_bbox[0] + note_bbox[2] <= 1240
    assert note_bbox[1] + note_bbox[3] <= 1754


def test_short_note_gap_changes_actual_centers_but_not_quarter_notes() -> None:
    short_score = parse_jianpu_score("1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1' |")
    wide_short, _ = _a4_svg_with_layout(short_score)
    compact_short, _ = _a4_svg_with_layout(short_score, short_note_gap_percent=20)

    wide_xs = _physical_note_xs(wide_short)
    compact_xs = _physical_note_xs(compact_short)
    assert compact_xs[-1] - compact_xs[0] < wide_xs[-1] - wide_xs[0]

    quarter_score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    wide_quarter, _ = _a4_svg_with_layout(quarter_score)
    compact_quarter, _ = _a4_svg_with_layout(quarter_score, short_note_gap_percent=20)
    assert _physical_note_xs(compact_quarter) == pytest.approx(
        _physical_note_xs(wide_quarter)
    )


@pytest.mark.parametrize(
    ("bar", "start", "stop"),
    [
        ("q1 q1 q1 q1 q1 q1 q1 q1 |", 80, 119),
        ("s1 s2 s3 s4 s5 s6 s7 s1' s2 s3 s4 s5 s6 s7 s1 s2 |", 91, 130),
    ],
)
def test_automatic_short_note_gaps_keep_responding_in_justified_rows(
    bar: str, start: int, stop: int
) -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + (bar + "\n") * 4)
    gaps = []
    for percent in range(start, stop + 1):
        layout = A4LayoutOptions(short_note_gap_percent=percent)
        svg = render_scores_a4_pages([score], layout=layout)[0].svg
        notes = _physical_note_xs(_root(svg))
        gaps.append(notes[1] - notes[0])
    assert all(left < right for left, right in pairwise(gaps))


def test_automatic_short_note_gap_is_available_at_the_minimum_width() -> None:
    score = parse_jianpu_score("1=C\n4/4\nq1 q1 q1 q1 q1 q1 q1 q1 |")

    def render(value: int, count: int) -> ET.Element:
        layout = A4LayoutOptions(
            short_note_gap_percent=value, measures_per_system=count
        )
        return _root(render_scores_a4_pages([score], layout=layout)[0].svg)

    automatic = render(20, 0)
    assert "short-notes" in automatic.attrib["data-layout-features"].split()
    assert (
        automatic.attrib["data-layout-drawing"]
        == render(42, 0).attrib["data-layout-drawing"]
    )
    assert (
        automatic.attrib["data-layout-drawing"]
        != render(100, 0).attrib["data-layout-drawing"]
    )
    assert "short-notes" not in render(20, 4).attrib["data-layout-features"].split()


def test_expanded_short_note_gap_increases_common_eighth_note_span() -> None:
    score = parse_jianpu_score("1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1 |")

    spans: list[float] = []
    for percent in (100, 110, 120):
        root, _page = _a4_svg_with_layout(
            score,
            short_note_gap_percent=percent,
        )
        positions = _physical_note_xs(root)
        spans.append(positions[-1] - positions[0])

    assert spans[0] < spans[1] < spans[2]


def test_expanded_short_note_gap_stays_inside_measure_barlines() -> None:
    score = parse_jianpu_score("1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1 |")
    events = score.measures[0].events
    style = PublicationStyle(short_note_gap_scale=1.8)
    left, right = 20.0, 400.0

    positions = _event_positions(events, left, right, score.measures[0], style)
    first_box = measure_event_ink(events[0], style)
    last_box = measure_event_ink(events[-1], style)

    assert positions[0] + first_box.left >= left - 1e-6
    assert positions[-1] + last_box.right <= right + 1e-6


def test_short_note_control_redistributes_elastic_space_without_collapsing_other_gaps() -> (
    None
):
    score = parse_jianpu_score("1=C\n4/4\nq1 q2 3 4 |")
    events = score.measures[0].events

    def gaps(scale: float) -> list[float]:
        positions = _event_positions(
            events,
            20.0,
            800.0,
            score.measures[0],
            PublicationStyle(short_note_gap_scale=scale),
        )
        return [right - left for left, right in pairwise(positions)]

    compact = gaps(0.2)
    standard = gaps(1.0)
    expanded = gaps(1.8)

    assert compact[0] < standard[0] <= expanded[0]
    assert min([*compact[1:], *standard[1:], *expanded[1:]]) > 0


def _dense_sixteenth_measure(count: int = 16) -> tuple[list[Event], Measure]:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 4),
            start=Fraction(index, 4),
            pitches=[JianpuPitch(index % 7 + 1)],
        )
        for index in range(count)
    ]
    measure = Measure(
        "1",
        duration=Fraction(count, 4),
        events=events,
        beats_per_measure=count // 4,
        beat_type=4,
    )
    return events, measure


def test_lower_short_note_gap_tightens_dense_within_beat_gaps() -> None:
    # Regression lock: the control used to be applied only above 1.0 while the
    # rhythm line's side extent was double-counted as per-event ink, so 20% /
    # 50% / 90% produced byte-identical spacing in a dense bar.
    events, measure = _dense_sixteenth_measure()

    def within_beat_gap(percent: int) -> float:
        style = PublicationStyle(short_note_gap_scale=percent / 100.0)
        width = _intrinsic_measure_width(measure, style)
        centers = _event_positions(events, 20.0, width - 20.0, measure, style)
        gaps = [right - left for left, right in pairwise(centers)]
        return min(gaps)

    tight = within_beat_gap(20)
    middle = within_beat_gap(70)
    loose = within_beat_gap(100)

    assert tight < middle < loose


def test_lower_short_note_gap_fits_more_measures_per_line() -> None:
    bar = " ".join(f"s{index % 7 + 1}" for index in range(16))
    score = parse_jianpu_score("1=C\n4/4\n" + " | ".join([bar] * 12) + " |")

    def first_row_measures(percent: int) -> int:
        page = render_scores_a4_pages(
            [score], layout=A4LayoutOptions(short_note_gap_percent=percent)
        )[0]
        rows: dict[float, int] = {}
        for x_value, y_value in re.findall(
            r'<line class="measure" x1="([-\d.]+)" y1="([-\d.]+)"', page.svg
        ):
            del x_value
            key = round(float(y_value), 1)
            rows[key] = rows.get(key, 0) + 1
        # Each row draws one leading barline plus one per measure.
        return max(rows.values()) - 1

    assert first_row_measures(20) > first_row_measures(100)


def test_compaction_preserves_clearance_without_artificial_uniform_beat_holes() -> None:
    events, measure = _dense_sixteenth_measure()
    style = PublicationStyle(short_note_gap_scale=0.2)
    positions = _event_positions(events, 100, 700, measure, style)
    for left, right, a, b in zip(events, events[1:], positions, positions[1:]):
        assert (
            b
            + measure_event_ink(right, style).left
            - a
            - measure_event_ink(left, style).right
            >= style.event_clearance - 1e-6
        )


def test_zero_beat_gap_or_unsplit_beams_keep_uniform_subdivisions_even() -> None:
    events, measure = _dense_sixteenth_measure()
    for style in [
        PublicationStyle(beat_boundary_gap=0),
        PublicationStyle(break_beams_at_beat=False),
    ]:
        centers = _event_positions(events, 100, 700, measure, style)
        gaps = [b - a for a, b in pairwise(centers)]
        assert gaps == pytest.approx([gaps[0]] * 15)


@pytest.mark.parametrize("body", ["q1 q2 3 q4 q5 6 |", "q1 q2 q3 q4 q5 q6 q7 q1' |"])
def test_automatic_layout_beat_gap_adjusts_past_the_default(body: str) -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + (body + "\n") * 8)
    gaps = []
    for percent in (25, 100, 200):
        options = A4LayoutOptions(measures_per_system=0, beat_gap_percent=percent)
        root = _root(render_scores_a4_pages([score], layout=options)[0].svg)
        positions = _physical_note_xs(root)
        gaps.append(positions[2] - positions[1])

    assert gaps[0] < gaps[1] < gaps[2]


def test_rhythm_line_is_not_clipped_in_a_dense_measure() -> None:
    bar = " ".join(f"s{index % 7 + 1}" for index in range(16))
    score = parse_jianpu_score("1=C\n4/4\n" + " | ".join([bar] * 12) + " |")
    page = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(short_note_gap_percent=20)
    )[0]
    root = _root(page.svg)
    style = PublicationStyle()
    lines = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]
    assert lines
    # A clipped run would lose its side extent at the measure inner bound; every
    # run here must still carry the full extent on both ends.
    for line in lines:
        width = float(line.attrib["x2"]) - float(line.attrib["x1"])
        assert width >= 2 * style.rhythm_line_side_extent


def test_short_note_control_never_bypasses_infeasible_hard_width() -> None:
    events, measure = _dense_sixteenth_measure(24)
    for scale in (0.2, 1.0, 1.8):
        with pytest.raises(RenderError):
            _event_positions(
                events, 100, 400, measure, PublicationStyle(short_note_gap_scale=scale)
            )


def test_part_gap_allows_zero_percent() -> None:
    assert A4LayoutOptions(part_gap_percent=0).part_gap_scale == 0
