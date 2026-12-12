from __future__ import annotations

from fractions import Fraction

import pytest
from score_trans.models.score import (
    Beam,
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render.engraving.beams import (  # noqa: E402
    _draw_explicit_beam_level,
    _draw_rhythm_lines,
    _draw_rhythm_run,
    _rhythm_line_base,
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    _Anchor,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.scene import (
    BBox,
    PublicationScene,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _root,
    _text_box,
)


def test_low_octave_dots_clear_the_drawn_explicit_beam_levels() -> None:
    events = [
        Event(
            "note",
            Fraction(1, 2),
            [JianpuPitch(4, octave=-2)],
            beams=[Beam("1", status), Beam("2", status)],
            start=Fraction(index, 2),
        )
        for index, status in enumerate(("begin", "end"))
    ]
    page = PublicationRenderer(PublicationStyle(measures_per_system=5)).render_scores(
        [JianpuScore(measures=[Measure("1", events=events)])]
    )[0]
    beams = [
        record.bbox
        for record in page.scene.geometry_records
        if "beam-line" in record.classes
    ]
    dots = [
        record.bbox
        for record in page.scene.geometry_records
        if record.kind == "octave-dot"
    ]

    assert len(beams) == 2 and len(dots) == 4
    assert min(dot.y for dot in dots) >= max(beam.y + beam.height for beam in beams) + 1
    assert dots[1].y - dots[0].y == pytest.approx(PublicationStyle().rhythm_dot_step)


def test_rhythm_runs_share_lowest_safe_baseline_in_a_measure() -> None:
    low = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(6, octave=-1)],
        voice="1",
    )
    normal = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(3)],
        voice="2",
    )
    scene = PublicationScene(320.0, 180.0, 0)
    anchors = [
        _Anchor(130.0, 100.0, BBox(120.0, 80.0, 20.0, 28.0), low),
        _Anchor(220.0, 100.0, BBox(210.0, 80.0, 20.0, 28.0), normal),
    ]

    _draw_rhythm_lines(scene, anchors, style=PublicationStyle())
    lines = [
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    ]

    assert len(lines) == 2
    assert float(lines[0].attrs["y1"]) == float(lines[1].attrs["y1"])


def test_rhythm_lines_ignore_non_rhythmic_high_chord_for_shared_baseline() -> None:
    high_chord = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(7, octave=2),
            JianpuPitch(5, octave=1),
            JianpuPitch(3),
            JianpuPitch(1, octave=-1),
        ],
        voice="1",
    )
    rhythmic = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(3)],
        voice="1",
    )
    scene = PublicationScene(320.0, 180.0, 0)
    anchors = [
        _Anchor(130.0, 100.0, BBox(120.0, 70.0, 20.0, 60.0), high_chord),
        _Anchor(220.0, 100.0, BBox(210.0, 90.0, 20.0, 28.0), rhythmic),
    ]

    _draw_rhythm_lines(scene, anchors, style=PublicationStyle())
    line = next(
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    )

    assert float(line.attrs["y1"]) == _rhythm_line_base(anchors[1], PublicationStyle())


def test_octave_dots_clear_actual_note_ink_bounds() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1, octave=1), JianpuPitch(6, octave=-1)],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    notes = [node for node in root.iter() if node.attrib.get("class") == "note"]
    dots = [node for node in root.iter() if node.attrib.get("class") == "octave-dot"]
    assert len(notes) == 2
    assert len(dots) == 2
    high_note_top = _text_box(notes[0])[1]
    low_note_bottom = _text_box(notes[1])[3]
    high_dot_bottom = float(dots[0].attrib["cy"]) + float(dots[0].attrib["r"])
    low_dot_top = float(dots[1].attrib["cy"]) - float(dots[1].attrib["r"])

    assert high_dot_bottom <= high_note_top - 3
    assert low_dot_top >= low_note_bottom + 3


def test_beam_line_stays_inside_measure_content() -> None:
    scene = PublicationScene(240.0, 160.0, 0)
    event = Event(kind="note", duration=Fraction(1, 2), pitches=[JianpuPitch(3)])
    anchors = [
        _Anchor(180.0, 100.0, BBox(170.0, 90.0, 18.0, 24.0), event),
        _Anchor(206.0, 100.0, BBox(196.0, 90.0, 18.0, 24.0), event),
    ]

    _draw_rhythm_run(scene, anchors, 1, left_limit=172.0, right_limit=212.0)
    line = next(
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    )

    assert float(line.attrs["x1"]) >= 172.0
    assert float(line.attrs["x2"]) <= 212.0


def test_explicit_beam_hook_is_clipped_to_measure_boundary() -> None:
    scene = PublicationScene(240.0, 160.0, 0)
    event = Event(
        kind="note",
        duration=Fraction(1, 16),
        pitches=[JianpuPitch(3)],
        beams=[Beam("1", "forward-hook")],
    )
    anchor = _Anchor(208.0, 100.0, BBox(198.0, 90.0, 18.0, 24.0), event)

    _draw_explicit_beam_level(
        scene,
        [anchor],
        1,
        left_limit=172.0,
        right_limit=212.0,
    )
    line = next(
        node for node in scene.nodes if "duration-line" in node.attrs.get("class", "")
    )

    assert float(line.attrs["x1"]) >= 172.0
    assert float(line.attrs["x2"]) <= 212.0


def test_span_primitives_emit_truthful_bboxes() -> None:
    source = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        source_ids=["note-span"],
        source_roles={"note": ["note-span"]},
        tie_start=True,
        slur_start=True,
    )
    target = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(4)],
        source_ids=["note-target"],
        source_roles={"note": ["note-target"]},
        tie_stop=True,
        slur_stop=True,
    )
    tuplet_events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            start=Fraction(index, 3),
            pitches=[JianpuPitch(index + 1)],
            tuplet_id="span-group",
            tuplet_count=3,
            source_ids=[f"tuplet-{index}"],
            source_roles={"note": [f"tuplet-{index}"]},
        )
        for index in range(3)
    ]
    score = JianpuScore(
        measures=[
            Measure("1", duration=Fraction(2), events=[source, target]),
            Measure("2", duration=Fraction(1), events=tuplet_events),
        ]
    )
    root = _root(render_score_svg(score))

    span_nodes = [
        node
        for node in root.iter()
        if node.attrib.get("class") in {"tie", "slur", "tuplet-bracket"}
    ]

    assert span_nodes
    assert all(
        len(node.attrib.get("data-bbox", "").split()) == 4 for node in span_nodes
    )


def test_rhythm_line_registers_span_bbox_for_source_map() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(3)],
        start=Fraction(0),
        source_ids=["beam-a"],
        source_roles={"note": ["beam-a"]},
    )
    second = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(4)],
        start=Fraction(1, 2),
        source_ids=["beam-b"],
        source_roles={"note": ["beam-b"]},
    )
    page = PublicationRenderer().render_scores(
        [
            JianpuScore(
                measures=[Measure("1", duration=Fraction(1), events=[first, second])]
            )
        ]
    )[0]

    line = next(
        node
        for node in page.scene.nodes
        if "duration-line" in node.attrs.get("class", "")
    )
    assert len(line.attrs.get("data-bbox", "").split()) == 4
    assert page.scene.source_boxes["beam-a"].height > 0
    assert page.scene.source_boxes["beam-b"].height > 0


def test_explicit_musicxml_beams_override_fallback_grouping() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 2),
            beams=[Beam("1", status)],
        )
        for index, status in enumerate(("begin", "end", "begin", "end"))
    ]
    root = _root(
        render_score_svg(
            JianpuScore(measures=[Measure("1", duration=Fraction(2), events=events)])
        )
    )
    lines = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]

    assert len(lines) == 2


def test_tuplet_notes_are_compact_and_share_a_rhythm_line() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            pitches=[JianpuPitch(index + 1)],
            start=Fraction(index, 3),
            tuplet_id="triplet-1",
            tuplet_count=3,
            tuplet_index=index,
        )
        for index in range(3)
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=events)])

    root = _root(render_score_svg(score))
    beams = [
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    ]
    notes = [
        node for node in root.iter() if "playback-note" in node.attrib.get("class", "")
    ]

    assert len(beams) == 1
    note_centers = [
        float(node.attrib["data-bbox"].split()[0])
        + float(node.attrib["data-bbox"].split()[2]) / 2
        for node in notes
    ]
    assert float(beams[0].attrib["x1"]) < note_centers[0]
    assert float(beams[0].attrib["x2"]) > note_centers[-1]
    assert note_centers[-1] - note_centers[0] <= 48
    assert any("tuplet-bracket" in node.attrib.get("class", "") for node in root.iter())
