from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import pytest
from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path
from score_trans.domain.mark_catalog import PERFORMANCE_MARKS, PerformanceMark
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure
from score_trans.services.render.engraving.mark_layout import mark_layouts
from score_trans.services.render.engraving.pitch_layout import pitch_layouts
from score_trans.services.render.engraving.scene import BBox
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_score_svg

TEXT_RENDERERS = {
    "accent",
    "marcato",
    "tenuto",
    "staccatissimo",
    "turn",
    "inverted-turn",
    "trill",
    "fermata",
    "upper-trill",
    "lower-trill",
    "down-bow",
    "up-bow",
    "throw-bow",
    "pluck",
    "breath-mark",
    "hook-string",
    "fingering",
    "open-string",
    "inner-string",
    "outer-string",
}
PRIMITIVE_TAGS = {"path", "line", "circle", "ellipse"}


def _root(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def _local_name(node: ET.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def _mark_group(root: ET.Element, mark_id: str) -> ET.Element:
    return next(
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and node.attrib.get("data-mark") == mark_id
    )


def _render_mark(
    mark: PerformanceMark, instrument_profile: str = "general"
) -> ET.Element:
    pitch = JianpuPitch(3)
    pitches = [pitch, JianpuPitch(5)] if mark.target == "chord" else [pitch]
    event = Event(kind="note", duration=Fraction(1), pitches=pitches)
    if mark.category == "articulation":
        event.articulations = [mark.id]
        event.articulation = mark.id
    elif mark.category == "ornament":
        event.ornaments = [mark.id]
    else:
        event.technical = [mark.id]
    score = JianpuScore(
        measures=[Measure("1", duration=Fraction(4), events=[event])],
        instrument_profile=instrument_profile,
    )
    return _root(render_score_svg(score))


def _bbox(node: ET.Element) -> BBox:
    x, y, width, height = (float(value) for value in node.attrib["data-bbox"].split())
    return BBox(x, y, width, height)


def _path_bbox(node: ET.Element) -> BBox:
    pen = BoundsPen(None)
    parse_path(node.attrib["d"], pen)
    assert pen.bounds is not None
    left, top, right, bottom = pen.bounds
    stroke = float(node.attrib.get("stroke-width", "0")) / 2
    return BBox(
        left - stroke,
        top - stroke,
        right - left + stroke * 2,
        bottom - top + stroke * 2,
    )


def _primitive_bbox(node: ET.Element) -> BBox:
    tag = _local_name(node)
    stroke = float(node.attrib.get("stroke-width", "0")) / 2
    if tag == "path":
        return _path_bbox(node)
    if tag == "line":
        x1 = float(node.attrib["x1"])
        x2 = float(node.attrib["x2"])
        y1 = float(node.attrib["y1"])
        y2 = float(node.attrib["y2"])
        return BBox(
            min(x1, x2) - stroke,
            min(y1, y2) - stroke,
            abs(x2 - x1) + stroke * 2,
            abs(y2 - y1) + stroke * 2,
        )
    if tag == "circle":
        cx = float(node.attrib["cx"])
        cy = float(node.attrib["cy"])
        radius = float(node.attrib["r"])
        return BBox(
            cx - radius - stroke,
            cy - radius - stroke,
            (radius + stroke) * 2,
            (radius + stroke) * 2,
        )
    if tag == "ellipse":
        cx = float(node.attrib["cx"])
        cy = float(node.attrib["cy"])
        rx = float(node.attrib["rx"])
        ry = float(node.attrib["ry"])
        return BBox(
            cx - rx - stroke,
            cy - ry - stroke,
            (rx + stroke) * 2,
            (ry + stroke) * 2,
        )
    raise AssertionError(f"unsupported performance-mark primitive: {tag}")


def _transformed_primitive_bbox(group: ET.Element, node: ET.Element) -> BBox:
    local = _primitive_bbox(node)
    match = re.fullmatch(
        r"translate\(([-\d.]+) ([-\d.]+)\) scale\(([-\d.]+)\)",
        group.attrib["transform"],
    )
    assert match is not None
    x, y, scale = (float(value) for value in match.groups())
    return BBox(
        x + local.x * scale,
        y + local.y * scale,
        local.width * scale,
        local.height * scale,
    )


def _contains(outer: BBox, inner: BBox, tolerance: float = 0.01) -> bool:
    return (
        outer.x <= inner.x + tolerance
        and outer.y <= inner.y + tolerance
        and outer.x + outer.width + tolerance >= inner.x + inner.width
        and outer.y + outer.height + tolerance >= inner.y + inner.height
    )


@pytest.mark.parametrize(
    ("mark_id", "codepoint"),
    (
        ("down-bow", 0xE610),
        ("up-bow", 0xE612),
        ("breath-mark", 0xE4CE),
        ("accent", 0xE4A0),
        ("marcato", 0xE4AC),
        ("tenuto", 0xE4A4),
        ("staccatissimo", 0xE4A6),
        ("fermata", 0xE4C0),
        ("trill-mark", 0xE566),
        ("turn", 0xE567),
        ("inverted-turn", 0xE569),
        ("upper-trill", 0xE56C),
        ("lower-trill", 0xE56D),
    ),
)
def test_standard_marks_use_pinned_smufl_glyphs(mark_id: str, codepoint: int) -> None:
    mark = next(item for item in PERFORMANCE_MARKS if item.id == mark_id)
    group = _mark_group(_render_mark(mark), mark_id)
    hidden_text = next(node for node in group.iter() if _local_name(node) == "text")
    glyph_group = next(
        node
        for node in group.iter()
        if "music-symbol" in node.attrib.get("class", "").split()
    )

    assert hidden_text.text == chr(codepoint)
    assert hidden_text.text != "\u25a1"
    assert float(glyph_group.attrib["data-font-size"]) > 15
    assert _bbox(group).width > 0
    assert _bbox(group).height > 0


@pytest.mark.parametrize(
    ("mark_id", "label"),
    (
        ("throw-bow", "九"),
        ("fingering-1", "一"),
        ("fingering-2", "二"),
        ("fingering-3", "三"),
        ("fingering-4", "四"),
        ("pluck", "+"),
        ("hook-string", "勹"),
        ("open-string", "0"),
        ("inner-string", "内"),
        ("outer-string", "外"),
    ),
)
def test_folk_text_marks_use_publication_labels(mark_id: str, label: str) -> None:
    mark = next(item for item in PERFORMANCE_MARKS if item.id == mark_id)
    group = _mark_group(_render_mark(mark), mark_id)
    hidden_text = next(node for node in group.iter() if _local_name(node) == "text")

    assert hidden_text.text == label
    assert any(_local_name(node) == "path" for node in group.iter())


@pytest.mark.parametrize("mark_id", ("doit", "falloff"))
def test_large_erhu_slides_are_clean_straight_slashes(mark_id: str) -> None:
    mark = next(item for item in PERFORMANCE_MARKS if item.id == mark_id)
    group = _mark_group(_render_mark(mark), mark_id)
    path = next(
        node
        for node in group.iter()
        if "performance-mark-primitive" in node.attrib.get("class", "").split()
    )

    assert "L" in path.attrib["d"]
    assert "Q" not in path.attrib["d"]
    assert "C" not in path.attrib["d"]


@pytest.mark.parametrize("mark_id", ("lower-return-slide", "upper-return-slide"))
def test_return_slides_are_open_hooks_not_closed_black_loops(mark_id: str) -> None:
    mark = next(item for item in PERFORMANCE_MARKS if item.id == mark_id)
    group = _mark_group(_render_mark(mark), mark_id)
    path = next(
        node
        for node in group.iter()
        if "performance-mark-primitive" in node.attrib.get("class", "").split()
    )

    assert "Q" in path.attrib["d"]
    assert "Z" not in path.attrib["d"]
    assert path.attrib["fill"] == "none"


@pytest.mark.parametrize("mark_id", ("lower-return-slide", "upper-return-slide"))
def test_return_slides_are_centered_above_the_note(mark_id: str) -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(5)],
        technical=[mark_id],
    )
    style = PublicationStyle()
    row = pitch_layouts(event, style)[0]
    layout = next(
        item for item in mark_layouts(event, style) if item.mark_id == mark_id
    )

    assert layout.ink_box.bottom <= row.note_box.top - style.event_clearance + 0.01
    assert layout.ink_box.left < 0 < layout.ink_box.right


def test_finger_pad_slide_is_a_dotted_slide_arrow_not_invented_double_curves() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(5)],
        technical=["finger-pad-slide"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    group = _mark_group(root, "finger-pad-slide")
    paths = [
        node
        for node in group.iter()
        if _local_name(node) == "path"
        and "performance-mark-primitive" in node.attrib.get("class", "").split()
    ]
    dots = [
        node
        for node in group.iter()
        if _local_name(node) == "circle" and node.attrib.get("fill") == "#171717"
    ]

    assert len(paths) == 1
    assert paths[0].attrib["d"].count("Q") == 1
    assert len(dots) == 1
    assert float(dots[0].attrib["r"]) == pytest.approx(1.8)


def test_turn_and_inverted_turn_are_distinct_standard_glyphs() -> None:
    turn = next(item for item in PERFORMANCE_MARKS if item.id == "turn")
    inverted = next(item for item in PERFORMANCE_MARKS if item.id == "inverted-turn")
    turn_group = _mark_group(_render_mark(turn), "turn")
    inverted_group = _mark_group(_render_mark(inverted), "inverted-turn")

    assert "\ue567" in ET.tostring(turn_group, encoding="unicode")
    assert "\ue569" in ET.tostring(inverted_group, encoding="unicode")
    assert ET.tostring(turn_group, encoding="unicode") != ET.tostring(
        inverted_group, encoding="unicode"
    )


def _slide_score(direction: str, *, unfinished: bool = False) -> JianpuScore:
    return JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(4),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(2),
                        pitches=[JianpuPitch(3)],
                        slide_start=True,
                        slide_direction=direction,
                    ),
                    Event(
                        kind="note",
                        duration=Fraction(2),
                        pitches=[JianpuPitch(5)],
                        slide_stop=not unfinished,
                    ),
                ],
            )
        ]
    )


def _slide_path(root: ET.Element) -> ET.Element:
    return next(
        node
        for node in root.iter()
        if "slide" in node.attrib.get("class", "").split()
        and node.attrib.get("data-span-kind") == "slide"
    )


def test_continuous_slide_is_a_curved_arrow_above_the_notes() -> None:
    root = _root(render_score_svg(_slide_score("up")))
    slide = _slide_path(root)
    d = slide.attrib["d"]

    assert "Q" in d
    assert d.count("L") == 2
    assert "Z" not in d
    assert float(slide.attrib["data-bbox"].split()[3]) >= 6


def test_unfinished_slide_continuation_does_not_draw_a_premature_arrow() -> None:
    root = _root(render_score_svg(_slide_score("up", unfinished=True)))
    slide = _slide_path(root)

    assert "Q" in slide.attrib["d"]
    assert "L" not in slide.attrib["d"]
    assert slide.attrib["data-continuation"] == "end"


def test_slide_direction_changes_the_curve_and_arrow_geometry() -> None:
    up = _slide_path(_root(render_score_svg(_slide_score("up"))))
    down = _slide_path(_root(render_score_svg(_slide_score("down"))))

    assert up.attrib["d"] != down.attrib["d"]


def test_slide_arc_contributes_to_publication_vertical_space() -> None:
    from score_trans.services.render.engraving.cells import _build_cells
    from score_trans.services.render.engraving.line_breaks import _break_systems

    plain = _slide_score("up")
    for event in plain.measures[0].events:
        event.slide_start = False
        event.slide_stop = False
        event.slide_direction = None

    def system_above(score: JianpuScore) -> float:
        style = PublicationStyle()
        systems = _break_systems(
            _build_cells([[score]], style), style, 1, reserve_number_space=False
        )
        vertical = systems[0].vertical
        assert vertical is not None
        return vertical.above

    assert system_above(_slide_score("up")) > system_above(plain)


def test_tremolo_renders_three_vector_slashes_instead_of_tofu() -> None:
    root = _root(
        render_score_svg(
            JianpuScore(
                measures=[
                    Measure(
                        "1",
                        events=[
                            Event(
                                kind="note",
                                duration=Fraction(1),
                                pitches=[JianpuPitch(3)],
                                ornaments=["tremolo"],
                            )
                        ],
                    )
                ]
            )
        )
    )

    group = _mark_group(root, "tremolo")
    paths = [node for node in group.iter() if _local_name(node) == "path"]

    assert len(paths) == 1
    assert len(re.findall(r"\bM\b", paths[0].attrib["d"])) == 3
    assert not any((node.text or "") in {"≋", "□"} for node in group.iter())


def test_arpeggio_renders_a_tall_vector_wave_instead_of_tofu() -> None:
    mark = next(mark for mark in PERFORMANCE_MARKS if mark.id == "arpeggio")
    group = _mark_group(_render_mark(mark), mark.id)
    path = next(node for node in group.iter() if _local_name(node) == "path")
    box = _path_bbox(path)

    assert box.height > box.width * 2
    assert path.get("fill") == "#171717"
    assert path.get("stroke") == "none"
    assert path.attrib["d"].count("M") == path.attrib["d"].count("Z") > 1
    assert not any((node.text or "") in {"∿", "□"} for node in group.iter())


def test_guzheng_flowers_use_before_and_on_beat_positions() -> None:
    style = PublicationStyle()
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        technical=["guzheng-board-front-flower", "guzheng-on-beat-flower"],
    )
    note_box = pitch_layouts(event, style)[0].note_box
    layouts = {item.mark_id: item for item in mark_layouts(event, style)}

    assert layouts["guzheng-board-front-flower"].ink_box.right < note_box.left
    assert layouts["guzheng-on-beat-flower"].ink_box.left > note_box.right


def test_guzheng_ornament_slides_have_the_correct_vertical_direction() -> None:
    for mark_id, start_y in (
        ("guzheng-ornament-up-slide", "6"),
        ("guzheng-ornament-down-slide", "-6"),
    ):
        mark = next(item for item in PERFORMANCE_MARKS if item.id == mark_id)
        group = _mark_group(_render_mark(mark), mark_id)
        path = next(
            node
            for node in group.iter()
            if "performance-mark-primitive" in node.attrib.get("class", "").split()
        )
        assert path.attrib["d"].startswith(f"M -6 {start_y} ")


def test_arpeggio_grows_to_cover_the_complete_chord_stack() -> None:
    style = PublicationStyle()
    heights = []
    for count in (2, 3, 4, 5):
        event = Event(
            kind="note",
            duration=Fraction(1),
            pitches=[
                JianpuPitch(1, octave=-1, accidental=Fraction(-1)),
                *[JianpuPitch(pitch) for pitch in range(2, count)],
                JianpuPitch(count, octave=1),
            ],
            technical=["arpeggio"],
        )
        rows = pitch_layouts(event, style)
        layout = next(
            item for item in mark_layouts(event, style) if item.mark_id == "arpeggio"
        )
        octave_dots = [box for row in rows for box in row.octave_boxes]
        accidental = next(row.accidental_box for row in rows if row.accidental_box)
        note_top = min(box.top for box in octave_dots)
        note_bottom = max(box.bottom for box in octave_dots)
        heights.append(layout.ink_box.bottom - layout.ink_box.top)

        assert layout.ink_box.top <= note_top + 0.01
        assert layout.ink_box.bottom >= note_bottom - 0.01
        assert 0 < accidental.left - layout.ink_box.right < style.mark_clearance

    assert heights == sorted(heights)
    assert heights[-1] > heights[0]


@pytest.mark.parametrize(
    "mark",
    [mark for mark in PERFORMANCE_MARKS if mark.category != "spanner"],
    ids=lambda mark: mark.id,
)
def test_registered_marks_render_through_the_graphics_contract(
    mark: PerformanceMark,
) -> None:
    group = _mark_group(_render_mark(mark), mark.id)
    classes = group.attrib["class"].split()

    assert mark.category in classes
    assert group.attrib["aria-label"] == mark.id
    assert _bbox(group).width > 0
    assert _bbox(group).height > 0
    assert not any(
        (node.text or "") == mark.id
        for node in group.iter()
        if mark.renderer not in TEXT_RENDERERS
    )


@pytest.mark.parametrize(
    "mark",
    [
        mark
        for mark in PERFORMANCE_MARKS
        if mark.category != "spanner" and mark.renderer not in TEXT_RENDERERS
    ],
    ids=lambda mark: mark.id,
)
def test_vector_mark_bbox_contains_every_rendered_primitive(
    mark: PerformanceMark,
) -> None:
    group = _mark_group(_render_mark(mark), mark.id)
    group_box = _bbox(group)
    primitives = [
        node
        for node in group.iter()
        if _local_name(node) in PRIMITIVE_TAGS
        and "performance-mark-primitive" in node.attrib.get("class", "").split()
    ]

    assert primitives
    assert all(
        _contains(group_box, _transformed_primitive_bbox(group, node))
        for node in primitives
    )


def test_board_front_flower_has_the_crossbar_inside_its_star() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        technical=["guzheng-board-front-flower"],
    )
    group = _mark_group(
        _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])]))),
        "guzheng-board-front-flower",
    )
    path = next(node for node in group.iter() if node.tag.endswith("path"))

    assert "M -6 -6 H 6" in path.attrib["d"]
    assert "M -7 3 H 7" in path.attrib["d"]


def test_vector_mark_primitives_have_explicit_export_paint() -> None:
    mark = next(mark for mark in PERFORMANCE_MARKS if mark.id == "string-sweep")
    group = _mark_group(_render_mark(mark), mark.id)
    primitives = [
        node
        for node in group.iter()
        if "performance-mark-primitive" in node.attrib.get("class", "").split()
    ]

    assert primitives
    for primitive in primitives:
        classes = primitive.attrib["class"].split()
        if "performance-mark-stroke" in classes:
            assert primitive.attrib["stroke"] == "#171717"
            assert float(primitive.attrib["stroke-width"]) > 0
            assert primitive.attrib["fill"] == "none"
        if "performance-mark-fill" in classes:
            assert primitive.attrib["fill"] == "#171717"


def test_performance_mark_group_carries_exact_source_semantics() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, source_id="note-3")],
        technical=["guzheng-vibrato"],
        source_ids=["note-3", "vibrato-3"],
        source_roles={"note": ["note-3"], "technical": ["vibrato-3"]},
    )
    score = JianpuScore(measures=[Measure("1", events=[event])])

    group = _mark_group(_root(render_score_svg(score)), "guzheng-vibrato")

    assert group.attrib["data-source-role"] == "technical"
    assert group.attrib["data-source-ids"] == "vibrato-3"


def test_mark_reference_matches_the_catalog() -> None:
    reference = Path(__file__).resolve().parents[1] / "docs/performance-marks.md"
    rows = [
        line.split("|")[1:-1]
        for line in reference.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `")
    ]
    by_id = {row[0].strip(" `"): row for row in rows}
    assert len(rows) == len(by_id)
    assert set(by_id) == {mark.id for mark in PERFORMANCE_MARKS}
    assert "ornament-note" not in by_id
    for mark in PERFORMANCE_MARKS:
        _, _, usage, _, scope = by_id[mark.id]
        expected = mark.syntax or f"^{mark.token} "
        assert usage.strip(" `").startswith(expected), mark.id
        assert scope.strip() == (f"`(^{mark.token})`" if mark.measure_scope else "—")


def test_ruan_specific_string_sweep_uses_the_declared_ink_box() -> None:
    mark = next(item for item in PERFORMANCE_MARKS if item.id == "string-sweep")
    group = _mark_group(_render_mark(mark, "ruan"), mark.id)
    primitives = [
        node
        for node in group.iter()
        if "performance-mark-primitive" in node.attrib.get("class", "").split()
    ]

    assert primitives
    assert all(
        _contains(_bbox(group), _transformed_primitive_bbox(group, node))
        for node in primitives
    )
