from __future__ import annotations

from fractions import Fraction
from itertools import pairwise

import pytest
from score_trans.models.common.errors import RenderError
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render.engraving.geometry import (
    measure_event_ink,  # noqa: E402
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
)
from score_trans.services.render.engraving.spacing import duration_spring
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _intrinsic_measure_width,
    _root,
)


def test_dense_measure_minimum_width_uses_visual_span_not_token_padding() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            start=Fraction(index, 2),
            pitches=[JianpuPitch(3)],
        )
        for index in range(12)
    ]
    measure = Measure("1", duration=Fraction(6), events=events)

    assert _intrinsic_measure_width(measure, PublicationStyle()) < 520


def test_multiple_tuplet_groups_reuse_space_between_groups() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 6),
            start=Fraction(index, 6),
            pitches=[JianpuPitch(index % 7 + 1)],
            tuplet_id=f"group-{index // 6}",
            tuplet_count=6,
            tuplet_index=index % 6,
        )
        for index in range(24)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    positions = _event_positions(events, 100.0, 900.0, measure, style)
    boxes = [measure_event_ink(event, style) for event in events]
    visual_gaps = [
        positions[index + 1]
        + boxes[index + 1].left
        - positions[index]
        - boxes[index].right
        for index in range(len(events) - 1)
    ]
    internal_gaps = [
        gap for index, gap in enumerate(visual_gaps) if index not in {5, 11, 17}
    ]
    group_gaps = [visual_gaps[index] for index in (5, 11, 17)]

    assert max(group_gaps) - max(internal_gaps) < 24
    assert min([*group_gaps, *internal_gaps]) >= 6 - 1e-6
    assert max(internal_gaps) - min(internal_gaps) < 16


def test_multiple_tuplet_groups_keep_a_small_boundary_gap_when_compressed() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 6),
            start=Fraction(index, 6),
            pitches=[JianpuPitch(index % 7 + 1)],
            tuplet_id=f"group-{index // 6}",
            tuplet_count=6,
            tuplet_index=index % 6,
        )
        for index in range(24)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    positions = _event_positions(events, 100.0, 600.0, measure, style)
    boxes = [measure_event_ink(event, style) for event in events]
    visual_gaps = [
        positions[index + 1]
        + boxes[index + 1].left
        - positions[index]
        - boxes[index].right
        for index in range(len(events) - 1)
    ]
    internal_gaps = [
        gap for index, gap in enumerate(visual_gaps) if index not in {5, 11, 17}
    ]
    group_gaps = [visual_gaps[index] for index in (5, 11, 17)]

    assert min([*group_gaps, *internal_gaps]) >= 6 - 1e-6


def test_multiple_tuplet_groups_have_compact_intrinsic_width() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 6),
            start=Fraction(index, 6),
            pitches=[JianpuPitch(index % 7 + 1)],
            tuplet_id=f"group-{index // 6}",
            tuplet_count=6,
            tuplet_index=index % 6,
        )
        for index in range(24)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)

    assert _intrinsic_measure_width(measure, PublicationStyle()) < 650


def _sixteenth_run(count: int = 16) -> tuple[list[Event], Measure]:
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


@pytest.mark.parametrize("right", [640, 900, 1600])
def test_uniform_sixteenths_have_small_gaps_between_beat_groups(right: float) -> None:
    events, measure = _sixteenth_run()
    positions = _event_positions(events, 100, right, measure, PublicationStyle())
    gaps = [b - a for a, b in pairwise(positions)]
    within = [gap for index, gap in enumerate(gaps) if index % 4 != 3]
    across = gaps[3::4]

    assert within == pytest.approx([within[0]] * 12)
    assert across == pytest.approx([across[0]] * 3)
    assert 1.05 < across[0] / within[0] < 1.2
    assert positions[4] == pytest.approx((positions[0] + positions[8]) / 2)


def test_infeasible_dense_measure_cannot_silently_compress_past_ink() -> None:
    events, measure = _sixteenth_run(24)
    with pytest.raises(RenderError, match="超出可用宽度"):
        _event_positions(events, 100, 400, measure, PublicationStyle())


def test_one_note_per_beat_has_no_boundary_gap() -> None:
    # 4 quarter notes: one event per beat is not "subdivided", so no beat gap
    # is applied and spacing stays perfectly even.
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            start=Fraction(index),
            pitches=[JianpuPitch(index % 7 + 1)],
        )
        for index in range(4)
    ]
    measure = Measure(
        "1", duration=Fraction(4), events=events, beats_per_measure=4, beat_type=4
    )
    centers = _event_positions(events, 100.0, 900.0, measure, PublicationStyle())
    gaps = [right - left for left, right in pairwise(centers)]

    assert max(gaps) - min(gaps) < 1.0


def test_compound_meter_eighths_leave_one_gap_between_dotted_quarter_beats() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            start=Fraction(index, 2),
            pitches=[JianpuPitch(index % 7 + 1)],
        )
        for index in range(6)
    ]
    measure = Measure(
        "1", duration=Fraction(3), events=events, beats_per_measure=6, beat_type=8
    )
    centers = _event_positions(events, 100.0, 900.0, measure, PublicationStyle())
    gaps = [right - left for left, right in pairwise(centers)]

    assert [gaps[i] for i in (0, 1, 3, 4)] == pytest.approx([gaps[0]] * 4)
    assert 1.05 < gaps[2] / gaps[0] < 1.2


def test_mixed_duration_spring_keeps_quarter_wider_than_eighth() -> None:
    style = PublicationStyle()
    assert duration_spring(Fraction(1), Fraction(1, 2), style) > duration_spring(
        Fraction(1, 2), Fraction(1, 2), style
    )


def test_narrow_measure_keeps_visual_slots_inside_content() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            start=Fraction(index),
            pitches=[
                JianpuPitch(
                    3,
                    accidental_text="♯♯♯♯" if index == 0 else None,
                )
            ],
        )
        for index in range(3)
    ]
    measure = Measure("1", duration=Fraction(3), events=events)
    centers = _event_positions(events, 100.0, 260.0, measure, PublicationStyle())
    boxes = [
        (box.left, box.right)
        for box in (measure_event_ink(event, PublicationStyle()) for event in events)
    ]

    assert all(
        100.0 <= center + left and center + right <= 260.0
        for center, (left, right) in zip(centers, boxes, strict=True)
    )
    visual_gaps = [
        (centers[index + 1] + boxes[index + 1][0]) - (centers[index] + boxes[index][1])
        for index in range(len(centers) - 1)
    ]
    assert max(visual_gaps) - min(visual_gaps) < 18


def test_overfull_dense_measure_requests_more_width() -> None:
    events = [
        Event("note", Fraction(1, 3), [JianpuPitch(3)], start=Fraction(index, 3))
        for index in range(18)
    ]
    measure = Measure("1", duration=Fraction(6), events=events)
    with pytest.raises(RenderError, match="超出可用宽度"):
        _event_positions(events, 100, 300, measure, PublicationStyle())


def test_low_octave_dot_stays_below_duration_lines() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1, 4),
        pitches=[JianpuPitch(6, octave=-1)],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    dot = next(node for node in root.iter() if node.attrib.get("class") == "octave-dot")
    lines = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]

    assert lines
    lowest_line = max(float(line.attrib["y1"]) for line in lines)
    assert float(dot.attrib["cy"]) >= lowest_line + 8
