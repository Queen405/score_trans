from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from itertools import pairwise

import pytest
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render.engraving.beams import (  # noqa: E402
    _draw_rhythm_lines,
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    _Anchor,
)
from score_trans.services.render.engraving.pitch_layout import (
    pitch_layouts,  # noqa: E402
)
from score_trans.services.render.engraving.scene import (
    BBox,
    PublicationScene,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
)

from tests.fixtures.render_cases import (
    long_duration_score,
)
from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _text_box,
    _translate,
)


def test_chord_lowest_tone_aligns_with_single_note_baseline() -> None:
    chord = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(5, accidental_text="###"),
            JianpuPitch(3),
            JianpuPitch(1),
        ],
    )
    rows = pitch_layouts(chord, PublicationStyle())
    assert [row.pitch.degree for row in rows] == [5, 3, 1]
    assert [row.y for row in rows] == sorted(row.y for row in rows)
    assert rows[-1].y == pytest.approx(0)

    score = JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(2),
                events=[
                    chord,
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(1)],
                    ),
                ],
            )
        ]
    )
    root = _root(render_score_svg(score))
    chord_group = next(
        node for node in root.iter() if node.attrib.get("data-note-token") == "[5+3+1]"
    )
    single_group = next(
        node for node in root.iter() if node.attrib.get("data-note-token") == "1"
    )

    def lowest_pitch_baseline(group: ET.Element) -> float:
        lowest = next(
            node for node in group.iter() if node.attrib.get("aria-label") == "1"
        )
        return _translate(lowest)[1]

    assert lowest_pitch_baseline(chord_group) == pytest.approx(
        lowest_pitch_baseline(single_group)
    )


def test_chord_glyph_profile_is_anisotropically_scaled_and_bbox_matches() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n[5+3+1] 1 |"))
    chord_group = next(
        node for node in root.iter() if node.attrib.get("data-note-token") == "[5+3+1]"
    )
    chord_notes = [
        node for node in chord_group.iter() if node.attrib.get("class") == "note"
    ]
    assert len(chord_notes) == 3
    style = PublicationStyle()
    for note in chord_notes:
        assert float(note.attrib["data-scale-x"]) == pytest.approx(
            style.chord_scale_x * style.note_width_scale
        )
        assert float(note.attrib["data-scale-y"]) == pytest.approx(style.chord_scale_y)
        bbox = _bbox(note)
        assert bbox[2] > 0 and bbox[3] > 0

    chord_bottom = max(_bbox(note)[1] + _bbox(note)[3] for note in chord_notes)
    single_group = next(
        node for node in root.iter() if node.attrib.get("data-note-token") == "1"
    )
    single_note = next(
        node for node in single_group.iter() if node.attrib.get("class") == "note"
    )
    single_box = _bbox(single_note)
    assert chord_bottom == pytest.approx(single_box[1] + single_box[3], abs=0.02)
    assert max(_bbox(note)[3] for note in chord_notes) < single_box[3]


def test_chord_dots_use_compressed_profile_and_dashes_use_normal_stroke() -> None:
    event = Event(
        kind="note",
        duration=Fraction(3, 2),
        dotted=1,
        pitches=[JianpuPitch(5, octave=1), JianpuPitch(3), JianpuPitch(1, octave=-1)],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))

    octave_dots = [
        node for node in root.iter() if node.attrib.get("class") == "octave-dot"
    ]
    rhythm_dots = [
        node for node in root.iter() if node.attrib.get("class") == "rhythm-dot"
    ]
    style = PublicationStyle()
    assert len(octave_dots) == 2
    assert all(
        float(node.attrib["r"])
        == pytest.approx(
            style.octave_dot_radius * style.chord_octave_dot_scale, abs=0.001
        )
        for node in octave_dots
    )
    assert len(rhythm_dots) == 3
    assert float(rhythm_dots[0].attrib["r"]) == pytest.approx(
        style.rhythm_dot_radius * style.chord_rhythm_scale, abs=0.001
    )
    long_chord = Event(
        kind="note",
        duration=Fraction(3),
        pitches=[JianpuPitch(5), JianpuPitch(3), JianpuPitch(1)],
    )
    extended_root = _root(
        render_score_svg(JianpuScore(measures=[Measure("1", events=[long_chord])]))
    )
    extension_lines = [
        node
        for node in extended_root.iter()
        if node.attrib.get("class") == "extension-line"
    ]
    assert len(extension_lines) == 2
    assert all(
        float(node.attrib["stroke-width"])
        == pytest.approx(style.stroke_width, abs=0.001)
        for node in extension_lines
    )
    assert all(
        float(node.attrib["x2"]) - float(node.attrib["x1"])
        == pytest.approx(style.extension_line_length)
        for node in extension_lines
    )


def test_dotted_quarter_note_renders_dot_without_extension_line() -> None:
    # 附点四分音符（1.5 拍）的小数部分由附点表达，不应再画延长横线。
    root = _root(render_score_svg(long_duration_score()))

    assert any(node.attrib.get("class") == "rhythm-dot" for node in root.iter())
    assert not any(node.attrib.get("class") == "extension-line" for node in root.iter())


def test_dotted_half_note_renders_dashes_without_rhythm_dot() -> None:
    # 附点二分音符（3 拍）是纯整数拍，用横线表达，不再画附点。
    root = _root(render_jianpu_svg("1=C\n4/4\nh1. 2 |"))

    dashes = [
        node for node in root.iter() if node.attrib.get("class") == "extension-line"
    ]
    assert len(dashes) == 2
    assert not any(node.attrib.get("class") == "rhythm-dot" for node in root.iter())


def _extension_centers(root: ET.Element) -> list[float]:
    return [
        (float(node.attrib["x1"]) + float(node.attrib["x2"])) / 2
        for node in root.iter()
        if node.attrib.get("class") == "extension-line"
    ]


def _note_centers(root: ET.Element) -> list[float]:
    centers: list[float] = []
    for node in root.iter():
        if node.attrib.get("class") == "note":
            values = [float(value) for value in node.attrib["data-bbox"].split()]
            centers.append(values[0] + values[2] / 2)
    return centers


def test_whole_note_dashes_fill_beat_slots_evenly() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\nw1 |"))

    notes = _note_centers(root)
    dashes = _extension_centers(root)
    assert len(notes) == 1
    assert len(dashes) == 3

    steps = [b - a for a, b in pairwise([notes[0], *dashes])]
    assert all(step > 20.0 for step in steps)
    assert max(steps) - min(steps) <= 1.0


def test_whole_note_measure_width_matches_quarter_note_measure() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\nw1 | 1 2 3 4 |"))
    normal_barlines = [
        float(node.attrib["x1"])
        for node in root.iter()
        if node.tag.endswith("line") and node.attrib.get("class") == "measure"
    ]
    terminal_barlines = [
        float(node.attrib["x1"])
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]
    barlines = sorted([36.0, *normal_barlines, max(terminal_barlines)])
    widths = [b - a for a, b in pairwise(barlines)]

    assert len(widths) >= 2
    assert abs(widths[0] - widths[1]) <= 8.0


def test_subbeat_note_extension_dash_sits_between_beat_slots() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 s3- 4 |"))

    notes = _note_centers(root)
    dashes = _extension_centers(root)
    assert len(notes) == 4
    assert len(dashes) == 1
    assert notes[2] < dashes[0] < notes[3]


def test_dotted_half_note_dashes_are_evenly_spaced() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\nh1. 2 |"))

    notes = _note_centers(root)
    dashes = _extension_centers(root)
    assert len(notes) == 2
    assert len(dashes) == 2
    assert notes[0] < dashes[0] < dashes[1] < notes[1]

    steps = [b - a for a, b in pairwise([notes[0], *dashes, notes[1]])]
    assert max(steps) - min(steps) <= 6.0


def test_consecutive_short_notes_break_at_unit_beats_by_default() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 2),
        )
        for index in range(4)
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(2), events=events)])

    root = _root(render_score_svg(score))
    beams = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]

    assert len(beams) == 2
    assert float(beams[0].attrib["x2"]) - float(beams[0].attrib["x1"]) > 20


def test_sixteenth_notes_share_two_compact_rhythm_lines() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 4),
        )
        for index in range(4)
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(1), events=events)])

    root = _root(render_score_svg(score))
    beams = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]

    assert len(beams) == 2
    notes = [note for note in root.iter() if note.attrib.get("class") == "note"]
    note_bottom = max(_text_box(note)[3] for note in notes)
    first, second = sorted(float(beam.attrib["y1"]) for beam in beams)
    stroke_width = float(beams[0].attrib["stroke-width"])
    assert 1.5 < first - stroke_width / 2 - note_bottom < 2.5
    assert stroke_width + 1 < second - first <= 4


def test_break_beams_at_beat_splits_rhythm_lines_per_beat() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 2),
        )
        for index in range(8)
    ]
    scene = PublicationScene(640.0, 180.0, 0)
    anchors = [
        _Anchor(
            60.0 * (index + 1),
            100.0,
            BBox(60.0 * (index + 1), 80.0, 20.0, 28.0),
            events[index],
        )
        for index in range(8)
    ]
    beat_boundaries = [Fraction(b) for b in (0, 1, 2, 3, 4)]

    _draw_rhythm_lines(
        scene,
        anchors,
        style=PublicationStyle(break_beams_at_beat=True),
        beat_boundaries=beat_boundaries,
    )
    lines = [
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    ]

    assert len(lines) == 4

    spans = sorted((float(node.attrs["x1"]), float(node.attrs["x2"])) for node in lines)
    for (prev_x1, prev_x2), (curr_x1, curr_x2) in zip(spans, spans[1:]):
        assert curr_x1 - prev_x2 >= 15.0


def test_break_beams_at_beat_disabled_keeps_continuous_line() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 2),
        )
        for index in range(8)
    ]
    scene = PublicationScene(640.0, 180.0, 0)
    anchors = [
        _Anchor(
            60.0 * (index + 1),
            100.0,
            BBox(60.0 * (index + 1), 80.0, 20.0, 28.0),
            events[index],
        )
        for index in range(8)
    ]
    beat_boundaries = [Fraction(b) for b in (0, 1, 2, 3, 4)]

    _draw_rhythm_lines(
        scene,
        anchors,
        style=PublicationStyle(break_beams_at_beat=False),
        beat_boundaries=beat_boundaries,
    )
    lines = [
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    ]

    assert len(lines) == 1


def test_break_beams_at_beat_splits_sixteenth_both_levels() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 4),
        )
        for index in range(8)
    ]
    scene = PublicationScene(640.0, 180.0, 0)
    anchors = [
        _Anchor(
            60.0 * (index + 1),
            100.0,
            BBox(60.0 * (index + 1), 80.0, 20.0, 28.0),
            events[index],
        )
        for index in range(8)
    ]
    beat_boundaries = [Fraction(b) for b in (0, 1, 2)]

    _draw_rhythm_lines(
        scene,
        anchors,
        style=PublicationStyle(break_beams_at_beat=True),
        beat_boundaries=beat_boundaries,
    )
    lines = [
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    ]

    assert len(lines) == 4
