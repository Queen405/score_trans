from __future__ import annotations

import re
from fractions import Fraction
from itertools import pairwise

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render.engraving.fonts import (
    ACCIDENTAL_FONT_WEIGHT,
)
from score_trans.services.render.engraving.positions import (  # noqa: E402
    _event_positions,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _text_box,
    _translate,
)


@pytest.mark.parametrize(("token", "glyph"), [("#", "♯"), ("b", "♭"), ("n", "♮")])
def test_accidental_tucks_into_the_upper_left_of_its_note(
    token: str, glyph: str
) -> None:
    score = parse_jianpu_score(f"1=C\n4/4\n{token}3 |")
    root = _root(render_score_svg(score))
    accidental = next(
        node for node in root.iter() if node.attrib.get("class") == "accidental"
    )
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    acc_left, acc_top, acc_width, acc_height = _bbox(accidental)
    note_left, note_top, _, note_height = _bbox(note)

    assert accidental.get("aria-label") == glyph
    assert accidental.get("data-font-face") == ("music" if token == "b" else "text")
    assert int(accidental.attrib["data-font-weight"]) == ACCIDENTAL_FONT_WEIGHT
    assert note_left - (acc_left + acc_width) == pytest.approx(
        PublicationStyle().accidental_clearance, abs=0.01
    )
    assert acc_top < note_top
    assert acc_top + acc_height == pytest.approx(
        note_top + note_height * 0.55, abs=0.01
    )


def test_accidental_does_not_shift_note_baseline() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            start=Fraction(index),
            pitches=[
                JianpuPitch(3, accidental=Fraction(1) if index == 0 else Fraction(0))
            ],
        )
        for index in range(2)
    ]
    root = _root(
        render_score_svg(
            JianpuScore(measures=[Measure("1", duration=Fraction(2), events=events)])
        )
    )
    note_baselines = [
        _translate(node)[1]
        for node in root.iter()
        if node.attrib.get("class") == "note"
    ]

    assert note_baselines[0] == note_baselines[1]


def test_chord_attachment_clearance() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(7),
            JianpuPitch(6, octave=-1),
            JianpuPitch(5, octave=-2),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    notes = [node for node in root.iter() if node.attrib.get("class") == "note"]
    dots = [node for node in root.iter() if node.attrib.get("class") == "octave-dot"]
    bottom_note = notes[2]
    middle_dot_bottom = float(dots[0].attrib["cy"]) + float(dots[0].attrib["r"])
    bottom_note_top = _text_box(bottom_note)[1]

    assert middle_dot_bottom + 4 <= bottom_note_top + 0.001


def test_chord_mark_stack_stays_above_highest_pitch_attachment() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(7, octave=1), JianpuPitch(3, octave=-1)],
        articulations=["accent"],
        ornaments=["trill"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    note_top = min(
        _text_box(node)[1] for node in root.iter() if node.attrib.get("class") == "note"
    )
    dot_top = min(
        float(node.attrib["cy"]) - float(node.attrib["r"])
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    )
    attachment_top = min(note_top, dot_top)
    marks = [
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and ({"articulation", "ornament"} & set(node.attrib.get("class", "").split()))
    ]

    assert len(marks) == 2
    assert all(_bbox(mark)[3] + 2 <= attachment_top for mark in marks)


def test_chord_accidentals_follow_their_pitch_rows() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(7, accidental=Fraction(1)),
            JianpuPitch(3, accidental=Fraction(-1)),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    notes = [node for node in root.iter() if node.attrib.get("class") == "note"]
    accidentals = [
        node for node in root.iter() if node.attrib.get("class") == "accidental"
    ]

    assert len(notes) == len(accidentals) == 2
    assert _translate(accidentals[0])[1] < _translate(accidentals[1])[1]
    assert all(
        _translate(accidental)[1] < _translate(note)[1]
        for accidental, note in zip(accidentals, notes, strict=True)
    )


def test_mark_bbox_contains_rendered_left_and_below_right_marks() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        technical=["arpeggio", "breath-mark"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    anchor = next(
        node for node in root.iter() if "source-anchor" in node.attrib.get("class", "")
    )
    anchor_box = _bbox(anchor)
    for mark in root.iter():
        if "performance-mark" in mark.attrib.get("class", "").split():
            left, top, right, bottom = _bbox(mark)
            assert left >= anchor_box[0]
            assert top >= anchor_box[1]
            assert right <= anchor_box[0] + anchor_box[2]
            assert bottom <= anchor_box[1] + anchor_box[3]


def test_tuplet_bracket_stays_above_extended_chord_attachments() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            start=Fraction(index, 3),
            pitches=[JianpuPitch(7, octave=2), JianpuPitch(5, octave=-1)],
            tuplet_id="triplet",
            tuplet_count=3,
        )
        for index in range(3)
    ]
    root = _root(
        render_score_svg(
            JianpuScore(measures=[Measure("1", duration=Fraction(1), events=events)])
        )
    )
    brackets = [
        node for node in root.iter() if node.attrib.get("class") == "tuplet-bracket"
    ]
    assert brackets
    bracket_y = min(
        float(re.search(r"M [-\d.]+ ([-\d.]+)", node.attrib["d"]).group(1))
        for node in brackets
    )  # type: ignore[union-attr]
    top_attachment = min(
        min(
            _text_box(node)[1]
            for node in root.iter()
            if node.attrib.get("class") == "note"
        ),
        min(
            float(node.attrib["cy"]) - float(node.attrib["r"])
            for node in root.iter()
            if node.attrib.get("class") == "octave-dot"
        ),
    )
    assert bracket_y + 2 <= top_attachment


def test_equal_duration_events_have_balanced_visual_slots() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            start=Fraction(index),
            pitches=[
                JianpuPitch(
                    3 + (index % 2),
                    accidental=Fraction(1) if index == 0 else Fraction(0),
                    accidental_text="♯♯♯" if index == 0 else None,
                )
            ],
            articulations=["accent"] if index == 0 else [],
        )
        for index in range(4)
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    centers = _event_positions(events, 100.0, 900.0, measure, PublicationStyle())
    gaps = [right - left for left, right in pairwise(centers)]

    assert max(gaps) - min(gaps) < 15
