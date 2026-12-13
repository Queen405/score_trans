from __future__ import annotations

from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render.engraving.mark_layout import mark_layouts  # noqa: E402
from score_trans.services.render.engraving.pitch_layout import (
    pitch_layouts,  # noqa: E402
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _translate,
)


def test_measure_attribute_does_not_shift_event_slots() -> None:
    plain = parse_jianpu_score("1=C\n4/4\n1 | 2 3 4 5 |")
    changed = parse_jianpu_score("1=C\n4/4\n1 | 2 3 4 5 |")
    changed.measures[1].target_key = "F"
    changed.measures[1].beats_per_measure = 3

    plain_notes = [
        node
        for node in _root(render_score_svg(plain)).iter()
        if node.attrib.get("class") == "note"
    ]
    changed_notes = [
        node
        for node in _root(render_score_svg(changed)).iter()
        if node.attrib.get("class") == "note"
    ]

    assert _translate(plain_notes[1])[0] == _translate(changed_notes[1])[0]


def test_mid_score_key_and_meter_clear_first_chord_and_measure_number() -> None:
    first = Measure("1", events=[Event("note", Fraction(1), [JianpuPitch(4)])])
    changed = Measure(
        "2",
        target_key="G",
        beats_per_measure=2,
        events=[
            Event(
                "note",
                Fraction(1),
                [JianpuPitch(1), JianpuPitch(3, octave=1)],
                articulations=["accent"],
                source_ids=["changed-note"],
            )
        ],
    )
    page = PublicationRenderer(PublicationStyle(measures_per_system=5)).render_scores(
        [JianpuScore(measures=[first, changed])]
    )[0]
    records = page.scene.geometry_records
    attribute = next(
        record.bbox for record in records if record.kind == "measure-attribute"
    )
    affected = [record.bbox for record in records if record.owner == "changed-note"]

    assert affected and attribute.x > 0 and attribute.y > 0
    assert attribute.y + attribute.height < min(box.y for box in affected)
    assert not any(
        "measure-attribute" in issue["classes"] for issue in page.scene.geometry_issues
    )


@pytest.mark.parametrize(
    "measures_per_system, margin_left", [(0, 80), (3, 80), (8, 80), (3, 4)]
)
def test_opening_repeat_clears_the_multi_part_system_connector(
    measures_per_system: int,
    margin_left: float,
) -> None:
    scores = [
        JianpuScore(
            part_index=part_index,
            part_name=("S", "A")[part_index],
            part_group=1,
            measures=[
                Measure(
                    "1",
                    repeat_start=part_index == 1,
                    events=[Event("note", Fraction(1), [JianpuPitch(3)])],
                )
            ],
        )
        for part_index in range(2)
    ]
    page = PublicationRenderer(
        PublicationStyle(
            measures_per_system=measures_per_system, margin_left=margin_left
        )
    ).render_scores(scores)[0]
    connector = next(
        record.bbox
        for record in page.scene.geometry_records
        if record.kind == "system-connector"
    )
    repeats = [
        record.bbox
        for record in page.scene.geometry_records
        if "repeat-barline" in record.classes
    ]

    assert len(repeats) == 2
    assert connector.x >= 0
    bracket = next(
        node
        for node in page.scene.nodes
        if node.attrs.get("class") == "system-bracket group-brace"
    )
    shaft, upper_hook, lower_hook = bracket.ink_boxes
    assert upper_hook.x + upper_hook.width > connector.x + connector.width
    assert upper_hook.y + upper_hook.height < connector.y
    assert lower_hook.y > connector.y + connector.height
    assert shaft.width > connector.width
    if margin_left == 80:
        assert min(
            box.x for box in repeats
        ) - connector.x - connector.width == pytest.approx(2)
        assert not any(
            "system-connector" in issue["classes"]
            for issue in page.scene.geometry_issues
        )


@pytest.mark.parametrize("left_margin", [4, 80])
def test_piano_brace_clears_the_opening_repeat(left_margin: float) -> None:
    scores = [
        JianpuScore(
            part_index=index,
            part_count=2,
            part_name="Piano",
            part_staff=str(index + 1),
            measures=[
                Measure(
                    "1",
                    repeat_start=True,
                    events=[Event("note", Fraction(4), [JianpuPitch(3)])],
                )
            ],
        )
        for index in range(2)
    ]
    style = PublicationStyle(margin_left=left_margin)
    [page] = PublicationRenderer(style).render_scores(scores)
    [connector] = [
        node
        for node in page.scene.nodes
        if node.attrs.get("class") == "system-connector"
    ]
    [brace] = [
        node.geometry_bbox
        for node in page.scene.nodes
        if node.attrs.get("class") == "system-brace"
    ]
    repeat_left = min(
        record.bbox.x
        for record in page.scene.geometry_records
        if "repeat-barline" in record.classes
    )
    assert brace is not None
    assert (
        0
        <= brace.x
        < brace.x + brace.width
        < float(connector.attrs["x1"])
        < repeat_left
    )
    line_left = float(connector.attrs["x1"]) - style.stroke_width / 2
    assert brace.width == pytest.approx(style.note_size * 0.35)
    assert line_left - brace.x - brace.width == pytest.approx(style.note_size * 0.12)
    assert float(connector.attrs["y1"]) - brace.y == pytest.approx(
        style.note_size * 0.1273
    )
    assert brace.y + brace.height - float(connector.attrs["y2"]) == pytest.approx(
        style.note_size * 0.1273
    )


def test_mark_placement_is_respected() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        technical=["scoop", "tremolo"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    marks = [
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and "technical" in node.attrib.get("class", "").split()
    ]
    note_x, _note_y = _translate(note)
    note_bottom = _bbox(note)[1] + _bbox(note)[3]
    positions = {node.attrib["aria-label"]: _translate(node) for node in marks}
    tremolo_box = _bbox(
        next(node for node in marks if node.attrib["data-mark"] == "tremolo")
    )

    assert positions["scoop"][0] < note_x
    assert positions["tremolo"][0] > note_x
    assert tremolo_box[1] < note_bottom < tremolo_box[1] + tremolo_box[3]


def test_left_mark_does_not_overlap_note_or_accidental_ink() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, accidental_text="####")],
        technical=["scoop"],
    )
    rows = pitch_layouts(event, PublicationStyle())
    marks = mark_layouts(event, PublicationStyle())
    scoop = next(mark for mark in marks if mark.mark_id == "scoop")

    assert all(
        scoop.ink_box.right <= box.left or scoop.ink_box.left >= box.right
        for row in rows
        for box in (row.note_box, row.accidental_box)
        if box is not None
    )


def test_above_marks_use_measured_stack_height() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, octave=1)],
        articulations=["fermata", "accent"],
    )
    marks = mark_layouts(event, PublicationStyle())
    ordered = sorted(marks, key=lambda mark: mark.ink_box.top)

    assert len(ordered) == 2
    assert ordered[0].ink_box.bottom + 2 <= ordered[1].ink_box.top


def test_semantic_note_and_mark_nodes_carry_exact_source_ids() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, source_id="note-3")],
        articulations=["accent"],
        source_ids=["note-3", "accent-3"],
        source_roles={"note": ["note-3"], "articulation": ["accent-3"]},
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    root = _root(render_score_svg(score))
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    mark = next(
        node for node in root.iter() if "articulation" in node.attrib.get("class", "")
    )

    assert note.attrib["data-source-ids"] == "note-3"
    assert note.attrib["data-source-role"] == "note"
    assert mark.attrib["data-source-ids"] == "accent-3"
    assert mark.attrib["data-source-role"] == "articulation"


def test_chord_note_roles_restore_exact_ids_after_text_round_trip() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, octave=1), JianpuPitch(1, octave=-1)],
        source_ids=["note-high", "note-low"],
        source_roles={"note": ["note-high", "note-low"]},
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    root = _root(render_score_svg(score))
    notes = {
        node.attrib["aria-label"]: node.attrib["data-source-ids"]
        for node in root.iter()
        if node.attrib.get("class") == "note"
    }

    assert notes == {"3": "note-high", "1": "note-low"}
    octave_dots = [
        node.attrib["data-source-ids"]
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    ]
    assert octave_dots == ["note-high", "note-low"]
