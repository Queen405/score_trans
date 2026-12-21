from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from itertools import pairwise

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.models.common.errors import RenderError
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render import (
    A4LayoutOptions,
)
from score_trans.services.render.engraving.geometry import (
    measure_event_ink,  # noqa: E402
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    _Cell,
)
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_text_layout,
)
from score_trans.services.render.engraving.pitch_layout import (
    pitch_layouts,  # noqa: E402
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
    _shared_cell_positions,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.rhythm_grid import (
    _system_common_shortest_duration,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
    render_scores_a4_pages,
)

from tests.fixtures.render_helpers import (
    _physical_note_xs,
    _root,
    _text_box,
)


@pytest.mark.parametrize("measures_per_system", [0, 3, 4, 5, 6, 7, 8])
def test_standalone_forced_page_break_is_honored_in_every_layout_mode(
    measures_per_system: int,
) -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + " ".join(["1 2 3 4 |"] * 5))
    score.measures[2].new_page = True

    pages = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(measures_per_system=measures_per_system)
    )

    assert len(pages) == 2
    assert pages[0].measure_ranges[0].end_measure_number == 2
    assert pages[1].measure_ranges[0].start_measure_number == 3


def test_fixed_mode_uses_shared_optical_grid_for_quarter_and_eighth_notes() -> None:
    style = PublicationStyle(measures_per_system=4)
    quarter_measure = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(start))
            for start in range(4)
        ],
    )
    eighth_measure = Measure(
        "2",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(1, 2), [JianpuPitch(2)], start=Fraction(start, 2))
            for start in range(8)
        ],
    )

    quarter = _event_positions(quarter_measure.events, 100, 500, quarter_measure, style)
    eighth = _event_positions(eighth_measure.events, 100, 500, eighth_measure, style)

    quarter_gaps = [right - left for left, right in zip(quarter, quarter[1:])]
    eighth_gaps = [right - left for left, right in zip(eighth, eighth[1:])]
    assert quarter_gaps == pytest.approx([quarter_gaps[0]] * 3)
    assert eighth_gaps[::2] == pytest.approx([eighth_gaps[0]] * 4)
    assert eighth_gaps[1::2] == pytest.approx([eighth_gaps[1]] * 3)
    assert 1 < eighth_gaps[1] / eighth_gaps[0] < 1.15
    assert quarter[0] > 100
    assert quarter[-1] < 500
    assert eighth[2] == pytest.approx((eighth[0] + eighth[4]) / 2)


def test_fixed_mode_shared_onsets_align_across_parts_with_beat_gaps() -> None:
    parts = parse_jianpu_parts(
        '// @part 1 name="Piano"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="Piano"\n1=C\n4/4\nq5 q6 q7 q1 q2 q3 q4 q5 |'
    )
    page = render_scores_a4_pages(
        [part.score for part in parts], layout=A4LayoutOptions(measures_per_system=4)
    )[0]
    root = _root(page.svg)
    xs = _physical_note_xs(root)
    quarters, eighths = xs[:4], xs[4:]
    assert len(eighths) == 8
    assert quarters == pytest.approx(eighths[::2])
    gaps = [b - a for a, b in pairwise(eighths)]
    assert gaps[1] > gaps[0]


def test_fixed_mode_lyrics_use_shared_optical_positions() -> None:
    style = PublicationStyle(measures_per_system=4)
    events = [
        Event(
            "note",
            Fraction(1),
            [JianpuPitch(1)],
            start=Fraction(0),
            lyric="a very long lyric that cannot move the note anchor",
        ),
        Event(
            "note",
            Fraction(1),
            [JianpuPitch(2)],
            start=Fraction(1),
            lyric="词",
        ),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)

    positions = _event_positions(events, 100, 900, measure, style)
    layouts = _measure_text_layout(
        measure,
        80,
        840,
        0,
        style,
        event_spans=[
            (event.start, event.start + event.duration, position)
            for event, position in zip(events, positions, strict=True)
        ],
    )

    assert positions[0] > 100
    for layout, position in zip(layouts, positions, strict=True):
        assert layout.bbox.x + layout.bbox.width / 2 == pytest.approx(position, abs=1.0)


def test_fixed_mode_long_notes_keep_extension_beat_slots() -> None:
    style = PublicationStyle(measures_per_system=4)
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(2), [JianpuPitch(1)], start=Fraction(0)),
            Event("note", Fraction(1), [JianpuPitch(2)], start=Fraction(2)),
            Event("note", Fraction(1), [JianpuPitch(3)], start=Fraction(3)),
        ],
    )

    positions = _event_positions(measure.events, 100, 500, measure, style)
    half_gap = positions[1] - positions[0]
    quarter_gap = positions[2] - positions[1]
    assert half_gap == pytest.approx(2 * quarter_gap)  # explicit extension slot


def test_fixed_mode_tuplet_attachment_expands_only_its_internal_gaps() -> None:
    style = PublicationStyle(measures_per_system=4)
    starts = [Fraction(0), Fraction(2, 3), Fraction(4, 3), Fraction(2), Fraction(3)]
    events = [
        Event(
            "note",
            Fraction(2, 3) if index < 3 else Fraction(1),
            [JianpuPitch(index + 1)],
            start=start,
            tuplet_id="triplet" if index < 3 else None,
            lyric="a wide lyric" if index == 1 else None,
        )
        for index, start in enumerate(starts)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    positions = _event_positions(events, 100, 600, measure, style)
    gaps = [right - left for left, right in pairwise(positions)]
    assert gaps[0] == pytest.approx(gaps[1])
    assert gaps[2] > 0


def test_system_spacing_reference_ignores_an_isolated_shorter_measure() -> None:
    eighths = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(1, 2), [JianpuPitch(1)], start=Fraction(0)),
            Event("note", Fraction(1, 2), [JianpuPitch(2)], start=Fraction(1, 2)),
        ],
    )
    with_sixteenth = Measure(
        "2",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(1, 4), [JianpuPitch(1)], start=Fraction(0)),
            Event("note", Fraction(1, 2), [JianpuPitch(2)], start=Fraction(1, 4)),
        ],
    )
    cells = [
        _Cell(0, [eighths], 200),
        _Cell(1, [eighths], 200),
        _Cell(2, [with_sixteenth], 200),
    ]
    assert _system_common_shortest_duration(cells) == Fraction(1, 2)


def test_fixed_mode_full_measure_note_and_rest_begin_at_first_beat() -> None:
    style = PublicationStyle(measures_per_system=4)
    for kind in ("note", "rest"):
        event = Event(
            kind,
            Fraction(4),
            [JianpuPitch(1)] if kind == "note" else [],
            start=Fraction(0),
        )
        measure = Measure("1", duration=Fraction(4), events=[event])
        position = _event_positions([event], 100, 500, measure, style)[0]
        assert position < 150
        assert position + measure_event_ink(event, style).left >= 100


def test_full_measure_event_uses_same_first_beat_as_other_parts() -> None:
    style = PublicationStyle(measures_per_system=4)
    full = Measure(
        "1",
        duration=Fraction(4),
        events=[Event("note", Fraction(4), [JianpuPitch(1)], start=Fraction(0))],
    )
    regular = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(i))
            for i in range(4)
        ],
    )
    assert _shared_cell_positions([full, full], 82, 400, style)[
        Fraction(0)
    ] == pytest.approx(
        _shared_cell_positions([full, regular], 82, 400, style)[Fraction(0)]
    )


def test_fixed_mode_overfull_measure_does_not_stack_extra_notes_at_right_edge() -> None:
    style = PublicationStyle(measures_per_system=4)
    events = [
        Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(index))
        for index in range(6)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    positions = _event_positions(events, 100, 500, measure, style)
    assert positions == sorted(positions)
    assert len(set(positions)) == len(events)
    assert positions[-1] < 500


def test_fixed_mode_underfull_measure_keeps_nominal_time_positions() -> None:
    style = PublicationStyle(measures_per_system=4)
    events = [
        Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(0)),
        Event("note", Fraction(1), [JianpuPitch(2)], start=Fraction(1)),
        Event("note", Fraction(1), [JianpuPitch(3)], start=Fraction(2)),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    positions = _event_positions(events, 100, 500, measure, style)
    assert 100 < positions[0] < positions[1] < positions[2] < 500
    assert positions[1] - positions[0] == pytest.approx(positions[2] - positions[1])


def test_fixed_mode_lyrics_widen_the_shared_grid_for_every_part() -> None:
    style = PublicationStyle(measures_per_system=4)
    plain_events = [
        Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(start))
        for start in range(4)
    ]
    lyric_events = [
        replace(event, lyric="a comparatively long lyric" if index == 0 else None)
        for index, event in enumerate(plain_events)
    ]
    plain = Measure("1", duration=Fraction(4), events=plain_events)
    with_lyric = Measure("1", duration=Fraction(4), events=lyric_events)

    plain_positions = _shared_cell_positions([plain, plain], 82, 400, style)
    lyric_positions = _shared_cell_positions([plain, with_lyric], 82, 400, style)

    assert lyric_positions[Fraction(1)] != pytest.approx(plain_positions[Fraction(1)])
    assert list(lyric_positions.values()) == sorted(lyric_positions.values())
    assert all(82 <= position <= 482 for position in lyric_positions.values())


def test_fixed_mode_time_anchor_fallbacks_remain_available() -> None:
    style = PublicationStyle(measures_per_system=4)
    missing_start = Measure(
        "1",
        duration=Fraction(4),
        events=[Event("note", Fraction(1), [JianpuPitch(1)], start=None)],
    )
    zero_duration = Measure(
        "2",
        duration=Fraction(0),
        events=[Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(0))],
    )

    assert (
        len(_event_positions(missing_start.events, 100, 500, missing_start, style)) == 1
    )
    assert (
        len(_event_positions(zero_duration.events, 100, 500, zero_duration, style)) == 1
    )


def test_fixed_mode_normalizes_time_within_each_time_signature() -> None:
    style = PublicationStyle(measures_per_system=4)
    measure = Measure(
        "1",
        duration=Fraction(2),
        events=[Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(1))],
    )

    assert _event_positions(measure.events, 100, 500, measure, style)[
        0
    ] == pytest.approx(300, abs=0.5)


def test_fixed_mode_extreme_content_reports_infeasible_measure() -> None:
    score = JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(4),
                events=[
                    Event(
                        "note",
                        Fraction(4),
                        [JianpuPitch(1)],
                        start=Fraction(0),
                        lyric="x" * 500,
                    )
                ],
            )
        ]
    )

    with pytest.raises(RenderError, match="第 1 小节.*超出页面"):
        PublicationRenderer(PublicationStyle(measures_per_system=4)).render_scores(
            [score]
        )


def test_chord_octave_dots_clear_the_shared_duration_lines() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1, 4),
        pitches=[
            JianpuPitch(2, octave=-1),
            JianpuPitch(5),
            JianpuPitch(7, octave=-2),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))

    dots = [node for node in root.iter() if node.attrib.get("class") == "octave-dot"]
    lines = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]
    assert len(dots) == 3
    assert len(lines) == 2
    dot_centers = sorted(float(node.attrib["cy"]) for node in dots)
    first_line, last_line = sorted(float(node.attrib["y1"]) for node in lines)
    half_stroke = float(lines[0].attrib["stroke-width"]) / 2
    radius = float(dots[0].attrib["r"])
    assert dot_centers[0] + radius < first_line - half_stroke
    assert all(center - radius > last_line + half_stroke for center in dot_centers[1:])


def test_low_octave_chord_geometry_does_not_expand_with_shorter_values() -> None:
    style = PublicationStyle()
    heights = []
    for prefix in ("", "q", "s"):
        event = (
            parse_jianpu_score(f"1=C\n4/4\n{prefix}[7,+5,+2,] |").measures[0].events[0]
        )
        rows = pitch_layouts(event, style)
        heights.append(measure_event_ink(event, style).height)
        assert len(rows) == 3
        assert rows[-1].y == pytest.approx(0)
        assert all(row.octave_boxes for row in rows)

    assert max(heights) <= min(heights) * 1.75


def test_low_octave_dot_without_duration_lines_keeps_original_position() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(6, octave=-1)],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))

    dot = next(node for node in root.iter() if node.attrib.get("class") == "octave-dot")
    note = next(
        node
        for node in root.iter()
        if node.attrib.get("class") == "note" and node.attrib.get("aria-label") == "6"
    )
    note_box = _text_box(note)
    assert float(dot.attrib["cy"]) > note_box[3]
