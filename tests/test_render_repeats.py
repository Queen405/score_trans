from __future__ import annotations

import re
from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render import (
    A4LayoutOptions,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
    render_scores_a4_publication_pages,
)

from tests.fixtures.render_helpers import (
    _root,
    _translate,
)


def test_sextuplet_notes_render_two_rhythm_line_levels() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 6),
            pitches=[JianpuPitch(index % 7 + 1)],
            start=Fraction(index, 6),
            tuplet_id="sextuplet-1",
            tuplet_count=6,
            tuplet_index=index,
        )
        for index in range(6)
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=events)])

    root = _root(render_score_svg(score))
    beams = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]

    assert len(beams) == 2
    levels = {float(node.attrib["y1"]) for node in beams}
    assert len(levels) == 2


def test_tuplet_lyric_clears_the_rhythm_line() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n$123$ 4 |\n/L: 春 江/"))

    beams = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]
    lyrics = [node for node in root.iter() if node.attrib.get("class") == "lyric"]

    assert beams and lyrics
    beam_bottom = max(float(node.attrib["y1"]) for node in beams)
    first_lyric_top = min(float(node.attrib["data-bbox"].split()[1]) for node in lyrics)
    assert first_lyric_top >= beam_bottom


def test_single_part_system_has_one_start_barline_and_terminal_barline() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 |"))
    system_brackets = [
        node for node in root.iter() if "system-bracket" in node.attrib.get("class", "")
    ]
    terminal_lines = [
        node
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]

    assert not system_brackets
    assert len(terminal_lines) == 2


@pytest.mark.parametrize("columns", [3, 6])
def test_repeat_start_owns_the_boundary_after_wrapping(columns: int) -> None:
    score = parse_jianpu_score(
        """1=C
4/4
1 2 3 4 | 2 3 4 5 | 3 4 5 6 |: 5 6 5 4 | 4 3 2 1 :| 3 2 1 0 ||"""
    )
    [page] = PublicationRenderer(
        PublicationStyle(measures_per_system=columns)
    ).render_scores([score])
    root = _root(page.svg)
    ordinary = [node for node in root.iter() if node.get("class") == "measure"]
    repeats = [
        node for node in root.iter() if node.get("class") == "measure repeat-barline"
    ]
    dots = [node for node in root.iter() if node.get("class") == "repeat-dot"]

    assert len(ordinary) == 3
    assert len(repeats) == 4
    assert len(dots) == 4
    first_y = float(ordinary[0].attrib["y1"])
    assert sum(float(node.attrib["y1"]) == first_y for node in ordinary) == (
        2 if columns == 3 else 3
    )
    start_thick, start_thin, end_thick, end_thin = repeats
    assert (float(start_thick.attrib["y1"]) > first_y) == (columns == 3)
    assert float(dots[0].attrib["cx"]) > float(start_thin.attrib["x1"])
    assert float(dots[2].attrib["cx"]) < float(end_thin.attrib["x1"])
    assert float(start_thick.attrib["x1"]) < float(start_thin.attrib["x1"])
    assert float(end_thin.attrib["x1"]) < float(end_thick.attrib["x1"])
    thin = float(ordinary[0].attrib["stroke-width"])
    for thick_line, thin_line in (
        (start_thick, start_thin),
        (end_thick, end_thin),
    ):
        assert float(thick_line.attrib["stroke-width"]) == pytest.approx(2.6 * thin)
        assert float(thin_line.attrib["stroke-width"]) == pytest.approx(thin)
        assert abs(float(thick_line.attrib["x1"]) - float(thin_line.attrib["x1"])) == (
            pytest.approx(3.6 * thin, abs=0.002)
        )
        for line in (thick_line, thin_line):
            assert line.attrib["stroke-linecap"] == "butt"
            assert float(line.attrib["y2"]) - float(line.attrib["y1"]) == (
                pytest.approx(float(ordinary[0].attrib["y2"]) - first_y, abs=0.002)
            )


@pytest.mark.parametrize("wrap", [False, True])
def test_adjacent_repeat_groups_draw_a_shared_boundary_only_within_a_row(
    wrap: bool,
) -> None:
    score = parse_jianpu_score("4/4 |: w1 :| |: w2 :| w3 ||")
    score.measures[1].new_system = wrap
    [page] = render_scores_a4_publication_pages(
        [score], layout=A4LayoutOptions(measures_per_system=8)
    )
    root = _root(page.svg)
    repeats = [
        node for node in root.iter() if node.get("class") == "measure repeat-barline"
    ]
    dots = [node for node in root.iter() if node.get("class") == "repeat-dot"]
    assert len(repeats) == (8 if wrap else 6)
    assert len(dots) == 8
    if not wrap:
        left, right = sorted(float(line.attrib["x1"]) for line in repeats[2:4])
        assert sum(float(dot.attrib["cx"]) < left for dot in dots[2:6]) == 2
        assert sum(float(dot.attrib["cx"]) > right for dot in dots[2:6]) == 2
    assert all(dot.get("fill") == "#171717" for dot in dots)
    assert not any(
        "repeat-dot" in issue["classes"] for issue in page.scene.geometry_issues
    )
    css = next(node.text for node in root.iter() if node.tag.endswith("style"))
    assert ".repeat-dot" not in css
    assert ".repeat-barline" not in css


def test_terminal_double_bar_matches_the_ordinary_note_band() -> None:
    root = _root(render_jianpu_svg("4/4 w1 | w2 ||"))
    ordinary = next(node for node in root.iter() if node.get("class") == "measure")
    lines = [
        node for node in root.iter() if node.get("class") == "measure terminal-barline"
    ]
    [left, right] = sorted(lines, key=lambda node: float(node.attrib["x1"]))
    thin = float(ordinary.attrib["stroke-width"])
    assert float(left.attrib["stroke-width"]) == pytest.approx(thin)
    assert float(right.attrib["stroke-width"]) == pytest.approx(2.6 * thin)
    assert float(right.attrib["x1"]) - float(left.attrib["x1"]) == pytest.approx(
        3.6 * thin, abs=0.002
    )
    for line in lines:
        assert line.get("stroke-linecap") == "butt"
        assert float(line.attrib["y2"]) - float(line.attrib["y1"]) == pytest.approx(
            float(ordinary.attrib["y2"]) - float(ordinary.attrib["y1"]), abs=0.002
        )
    css = next(node.text for node in root.iter() if node.tag.endswith("style"))
    assert ".terminal-barline" not in css


def test_ordinary_barlines_split_only_across_active_rows_inside_system() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\nw1 & w6, | 1 2 3 4 | 5 6 7 1 |"))

    def segments(index: int) -> list[tuple[float, float]]:
        measure = next(
            node for node in root.iter() if node.get("data-measure-key") == f"0:{index}"
        )
        return sorted(
            (float(node.attrib["y1"]), float(node.attrib["y2"]))
            for node in measure.iter()
            if node.get("class") == "measure"
        )

    first, second = segments(0), segments(1)
    assert len(first) == 2 and first[0][1] < first[1][0]
    assert len(second) == 1
    assert second[0] == pytest.approx(first[0])
    connector = next(
        node for node in root.iter() if node.get("class") == "system-connector"
    )
    bracket = next(
        node
        for node in root.iter()
        if "system-bracket" in node.get("class", "").split()
    )
    curves = re.findall(r"C ([^VCZ]+)", bracket.attrib["d"])
    hook_tops_and_bottoms = tuple(float(curves[i].split()[-1]) for i in (0, 2))
    expected = (first[0][0], first[-1][1])
    assert hook_tops_and_bottoms == pytest.approx(expected, abs=0.01)
    upper_gap = float(connector.attrib["y1"]) - expected[0]
    lower_gap = expected[1] - float(connector.attrib["y2"])
    assert upper_gap > 0
    assert upper_gap == pytest.approx(lower_gap, abs=0.01)
    hook_xs = tuple(float(curves[i].split()[-2]) for i in (0, 2))
    connector_right = (
        float(connector.attrib["x1"]) + float(connector.attrib["stroke-width"]) / 2
    )
    assert min(hook_xs) > connector_right


def test_ordinary_measure_barline_matches_the_note_band() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 | 5 6 7 1 |"))
    bar = next(node for node in root.iter() if node.attrib.get("class") == "measure")
    top, bottom = (float(bar.attrib[key]) for key in ("y1", "y2"))
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    _, baseline = _translate(note)
    note_size = PublicationStyle().note_size
    height = bottom - top
    assert height == pytest.approx(note_size * 1.25, abs=0.01)
    assert float(bar.attrib["stroke-width"]) == pytest.approx(height * 0.065, abs=0.01)
    assert (top + bottom) / 2 == pytest.approx(baseline - note_size * 0.30, abs=1)
    assert bar.attrib["stroke-linecap"] == "butt"


def test_tuplet_bracket_leaves_a_gap_for_its_number() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            pitches=[JianpuPitch(index + 1, octave=1)],
            start=Fraction(index, 3),
            tuplet_id="triplet-gap",
            tuplet_count=3,
        )
        for index in range(3)
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=events)])
    root = _root(render_score_svg(score))
    bracket = next(
        node for node in root.iter() if "tuplet-bracket" in node.attrib.get("class", "")
    )

    assert bracket.attrib["d"].count("M ") == 2
    assert bracket.attrib["d"].count(" C ") == 2
    assert " V " not in bracket.attrib["d"]
    assert bracket.attrib["d"].count(" H ") == 2
    number = next(node for node in root.iter() if node.get("class") == "tuplet-number")
    assert "matrix(1 0 -0.2 1 0 0)" in number.attrib["transform"]
