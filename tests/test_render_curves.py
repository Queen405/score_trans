from __future__ import annotations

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
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
)

from tests.fixtures.render_cases import (
    overfull_tail_duration_score,
)
from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _translate,
)


def test_measure_text_layout_emits_truthful_bbox_for_custom_font_size() -> None:
    block = TextBlock("大字", role="expression", font_size=48)
    score = JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(4),
                events=[
                    Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])
                ],
                text_blocks=[block],
            )
        ]
    )
    root = _root(render_score_svg(score))
    text = next(node for node in root.iter() if node.attrib.get("aria-label") == "大字")

    assert len(text.attrib.get("data-bbox", "").split()) == 4
    _left, _top, _width, height = _bbox(text)
    assert height > 20


def test_tie_and_slur_have_independent_source_targets() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        tie_start=True,
        slur_start=True,
        source_roles={"tie_start": ["tie-id"], "slur_start": ["slur-id"]},
    )
    second = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        tie_stop=True,
        slur_stop=True,
        source_roles={"tie_stop": ["tie-id"], "slur_stop": ["slur-id"]},
    )
    score = JianpuScore(
        measures=[Measure("1", duration=Fraction(2), events=[first, second])]
    )

    root = _root(render_score_svg(score))
    spans = {
        node.attrib["data-source-role"]: node.attrib["data-source-ids"]
        for node in root.iter()
        if node.attrib.get("data-source-role") in {"tie", "slur"}
    }

    assert spans == {"tie": "tie-id", "slur": "slur-id"}


@pytest.mark.parametrize("new_system", [False, True])
def test_tie_follows_voice_that_returns_to_single_row(new_system: bool) -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 & h0 0 q0 q6~ | ~q6 q0 0 h0 | 1 2 3 4 |")
    score.measures[1].new_system = new_system
    score.measures[2].new_system = True
    origin = next(event for event in score.measures[0].events if event.tie_start)
    destination = next(event for event in score.measures[1].events if event.tie_stop)
    origin.source_roles["tie_start"] = ["start-6"]
    destination.source_roles["tie_stop"] = ["stop-6"]

    root = _root(render_score_svg(score))
    ties = [node for node in root.iter() if node.get("class") == "tie"]
    if new_system:
        assert [
            (n.get("data-continuation"), n.get("data-source-ids")) for n in ties
        ] == [
            ("end", "start-6"),
            ("start", "start-6 stop-6"),
        ]
    else:
        assert len(ties) == 1
        assert ties[0].get("data-source-ids") == "start-6 stop-6"
        path = ties[0].attrib["d"]
        start_y = float(path.split()[2])
        end_y = float(path.split(" Q ")[2].split()[-1])
        assert start_y > end_y


def test_tie_follows_single_row_into_matching_numbered_voice() -> None:
    score = parse_jianpu_score("1=C\n4/4\nh0 0 q0 q6~ | w1 & ~q6 q0 0 h0 |")
    origin = score.measures[0].events[-1]
    destination = next(
        event
        for event in score.measures[1].events
        if event.tie_stop and event.pitches[0].degree == 6
    )
    origin.source_roles["tie_start"] = ["start-6"]
    destination.source_roles["tie_stop"] = ["stop-6"]

    root = _root(render_score_svg(score))
    [tie] = [node for node in root.iter() if node.get("class") == "tie"]
    assert tie.get("data-source-ids") == "start-6 stop-6"


def test_split_long_note_keeps_original_tie_end_when_voice_merges() -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 & h0 h6~ | ~6 2 3 4 |")
    origin = next(event for event in score.measures[0].events if event.tie_start)
    origin.source_roles["tie_start"] = ["half-note-6"]
    score.measures[1].events[0].source_roles["tie_stop"] = ["quarter-note-6"]

    root = _root(render_score_svg(score))
    [tie] = [node for node in root.iter() if node.get("class") == "tie"]
    assert tie.get("data-source-ids") == "half-note-6 quarter-note-6"


def test_implicit_tie_never_connects_to_rest_or_different_pitch() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1~ 0 2 3 | 4~ 5 6 7 |"))
    assert not any(node.get("class") == "tie" for node in root.iter())


def test_tie_does_not_follow_different_pitch_into_single_row() -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 & h0 0 q0 q6~ | ~q5 q0 0 h0 | 1 2 3 4 |")
    score.measures[2].new_system = True
    root = _root(render_score_svg(score))
    assert not any(node.get("class") == "tie" for node in root.iter())


@pytest.mark.parametrize("wrap", [False, True])
def test_chord_tie_matches_written_pitches_across_a_key_change(wrap: bool) -> None:
    score = parse_jianpu_score("1=C\n4/4\nw[1+3+5]~ |\n1=G\n~w[4,+6,+1] ||")
    score.measures[1].new_system = wrap
    root = _root(render_score_svg(score))
    ties = [node for node in root.iter() if node.get("class") == "tie"]
    assert len(ties) == (6 if wrap else 3)
    # The old degree-based check would match only degree 1, pairing C4 with G4.
    assert len({node.attrib["d"].split()[2] for node in ties}) == len(ties)


def test_same_row_tie_has_a_flat_top_while_slur_remains_an_arc() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        tie_start=True,
        slur_start=True,
        start=Fraction(0),
    )
    second = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        tie_stop=True,
        slur_stop=True,
        start=Fraction(1),
    )
    root = _root(
        render_score_svg(
            JianpuScore(
                measures=[Measure("1", duration=Fraction(4), events=[first, second])]
            )
        )
    )
    tie = next(node for node in root.iter() if node.attrib.get("class") == "tie")
    slur = next(node for node in root.iter() if node.attrib.get("class") == "slur")
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    note_x, _ = _translate(note)
    _, note_top, _, _ = _bbox(note)
    _, arc_top, _, arc_height = _bbox(tie)

    assert tie.attrib["d"].count(" H ") == 2
    assert tie.attrib["d"].count(" Q ") == 4
    assert " H " not in slur.attrib["d"]
    assert slur.attrib["d"].count(" C ") == 2
    assert arc_top + arc_height < note_top
    assert float(tie.attrib["d"].split()[1]) == pytest.approx(note_x, abs=0.01)


def test_tie_across_systems_retains_two_open_ends() -> None:
    score = parse_jianpu_score("4/4 1 2 3 5~ | ~5 3 2 1 ||")
    score.measures[1].new_system = True
    root = _root(render_score_svg(score))
    first, second = [node for node in root.iter() if node.get("class") == "tie"]
    assert [first.get("data-continuation"), second.get("data-continuation")] == [
        "end",
        "start",
    ]
    for fragment in (first, second):
        assert fragment.attrib["d"].count(" Q ") == 2
        assert fragment.attrib["d"].count(" H ") == 2
    assert _bbox(first)[3] == pytest.approx(_bbox(second)[3], abs=0.01)
    assert _bbox(first)[3] == pytest.approx(
        PublicationStyle().note_size * 0.36, abs=0.01
    )


def test_tie_chain_has_equal_clearance_beside_an_upper_trill_and_across_rows() -> None:
    score = parse_jianpu_score("1=C\n3/8\n^sc 5.~ | ~5.~ | ~5.~ | ~s5 s4 q3 ||")
    score.measures[2].new_system = True
    root = _root(render_score_svg(score))
    ties = [n for n in root.iter() if n.get("class") == "tie"]
    assert [n.get("data-continuation") for n in ties] == [None, "end", "start", None]
    assert [_bbox(tie)[3] for tie in ties] == pytest.approx(
        [PublicationStyle().note_size * 0.36] * 4, abs=0.01
    )
    assert _bbox(ties[0])[1] == pytest.approx(_bbox(ties[1])[1], abs=0.01)
    assert _bbox(ties[2])[1] == pytest.approx(_bbox(ties[3])[1], abs=0.01)
    trill = next(
        n
        for n in root.iter()
        if n.get("data-mark") == "upper-trill"
        and "performance-mark" in n.get("class", "").split()
    )
    left, top, width, _ = _bbox(trill)
    assert left + width < _bbox(ties[0])[0]
    parent = next(node for node in root.iter() if trill in list(node))
    target = next(node for node in parent if node.get("class") == "note")
    reference = _root(render_jianpu_svg("1=C\n3/8\n^sc 5. ||"))
    reference_mark = next(
        node
        for node in reference.iter()
        if node.get("data-mark") == "upper-trill"
        and "performance-mark" in node.get("class", "").split()
    )
    reference_note = next(
        node for node in reference.iter() if node.get("class") == "note"
    )
    x, y = _translate(target)
    ref_x, ref_y = _translate(reference_note)
    ref_left, ref_top, _, _ = _bbox(reference_mark)
    assert (left - x, top - y) == pytest.approx(
        (ref_left - ref_x, ref_top - ref_y), abs=0.01
    )


def test_short_tie_with_two_wide_ornaments_keeps_a_visible_span() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n^sc s5~ ^sc ~s5 q5 h0 q0 |"))
    tie = next(node for node in root.iter() if node.get("class") == "tie")
    marks = [
        node
        for node in root.iter()
        if node.get("data-mark") == "upper-trill"
        and "performance-mark" in node.get("class", "").split()
    ]
    assert len(marks) == 2
    _, top, width, height = _bbox(tie)
    assert width >= PublicationStyle().note_size * 0.40
    assert top + height < min(_bbox(mark)[1] for mark in marks)


def test_slur_continues_as_a_horizontal_band_on_the_middle_system() -> None:
    score = parse_jianpu_score("4/4 (1 2 3 4 | 5 6 7 1' | 2' 3' 4' 5') ||")
    for measure in score.measures[1:]:
        measure.new_system = True
    root = _root(render_score_svg(score))
    paths = [node.attrib["d"] for node in root.iter() if node.get("class") == "slur"]
    assert len(paths) == 3
    assert "Q" in paths[0] and "H" in paths[0]
    assert "Q" not in paths[1] and "H" in paths[1]
    assert "Q" in paths[2] and "H" in paths[2]


def test_overfull_duration_does_not_cross_the_right_measure_barline() -> None:
    root = _root(render_score_svg(overfull_tail_duration_score()))
    barlines = [
        node
        for node in root.iter()
        if node.tag.endswith("line") and "measure" in node.attrib.get("class", "")
    ]
    assert barlines
    right_barline = max(float(node.attrib["x1"]) for node in barlines)
    extension_lines = [
        node for node in root.iter() if node.attrib.get("class") == "extension-line"
    ]

    assert extension_lines
    assert all(
        float(node.attrib["x2"]) <= right_barline - 4 for node in extension_lines
    ), [
        (node.attrib["x1"], node.attrib["x2"], right_barline)
        for node in extension_lines
    ]


def test_slur_levels_a_single_octave_across_barline() -> None:
    root = _root(render_jianpu_svg("4/4 0 0 (3 s5 s6 s7 s1' | q2') q0 0 0 0 |"))
    path = next(n.attrib["d"] for n in root.iter() if n.get("class") == "slur")
    fields = path.split()
    assert float(fields[2]) == pytest.approx(float(fields[9]))


def test_slur_clears_the_top_dot_of_an_intermediate_chord() -> None:
    root = _root(render_jianpu_svg("4/4 (2 [1'+3] 4 7) |"))
    dot = next(n for n in root.iter() if n.get("class") == "octave-dot")
    path = next(n.attrib["d"] for n in root.iter() if n.get("class") == "slur")
    fields = path.split()
    x1, y1, x2, y2, x3, y3, x4, y4 = [
        float(fields[i]) for i in (8, 9, 11, 12, 13, 14, 15, 16)
    ]
    # Sample the painted lower edge independently of the layout solver.
    cx, cy, r = (float(dot.attrib[k]) for k in ("cx", "cy", "r"))
    heights = []
    for step in range(1001):
        t = step / 1000
        u = 1 - t
        x = u**3 * x1 + 3 * u * u * t * x2 + 3 * u * t * t * x3 + t**3 * x4
        if abs(x - cx) <= r:
            heights.append(
                u**3 * y1 + 3 * u * u * t * y2 + 3 * u * t * t * y3 + t**3 * y4
            )
    assert max(heights) < cy - r - 3


def test_outer_slur_clears_nested_slur() -> None:
    root = _root(render_jianpu_svg("4/4 (2 (3 4) 7) |"))
    inner, outer = [_bbox(n) for n in root.iter() if n.get("class") == "slur"]
    assert outer[2] > inner[2]
    assert outer[1] < inner[1] - 5


def test_cross_bar_slur_has_space_below_measure_number() -> None:
    root = _root(render_jianpu_svg("4/4 0 0 (3 s5 s6 s7 s1' | q2') q0 0 0 0 |"))
    label = next(
        n
        for n in root.iter()
        if n.get("class") == "measure-no" and n.get("aria-label") == "2"
    )
    arc = next(n for n in root.iter() if n.get("class") == "slur")
    assert _bbox(label)[1] + _bbox(label)[3] < _bbox(arc)[1]


def test_slur_preserves_a_large_endpoint_difference() -> None:
    root = _root(render_jianpu_svg("4/4 (3 4 5 3'') |"))
    path = next(n.attrib["d"] for n in root.iter() if n.get("class") == "slur")
    fields = path.split()
    assert float(fields[2]) - float(fields[9]) > 15


def test_nested_slurs_clear_chords_on_both_sides_of_a_system_break() -> None:
    score = parse_jianpu_score("4/4 (1 (2 [3+1'] 4 | 5 [6+2'] 7) 1) |")
    score.measures[1].new_system = True
    root = _root(render_score_svg(score))
    arcs = [n for n in root.iter() if n.get("class") == "slur"]
    dots = [n for n in root.iter() if n.get("class") == "octave-dot"]
    assert len(arcs) == 4
    assert len(dots) == 2
    for row, dot in enumerate(dots):
        inner, outer = arcs[2 * row : 2 * row + 2]
        assert inner.get("data-continuation") == ("end" if row == 0 else "start")
        assert _bbox(outer)[1] < _bbox(inner)[1] - 5
        assert _bbox(inner)[1] + _bbox(inner)[3] < float(dot.attrib["cy"]) - float(
            dot.attrib["r"]
        )


def test_incoming_slur_starts_clear_of_row_number() -> None:
    score = parse_jianpu_score("4/4 (1 2 3 4 | 5 6 7 1') |")
    score.measures[1].new_system = True
    root = _root(render_score_svg(score))
    label = next(
        _bbox(n)
        for n in root.iter()
        if n.get("class") == "measure-no" and n.get("aria-label") == "2"
    )
    arc = next(
        _bbox(n)
        for n in root.iter()
        if n.get("class") == "slur" and n.get("data-continuation") == "start"
    )
    assert arc[0] > label[0] + label[2]
