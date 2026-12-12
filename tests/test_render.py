from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.exec.render.actions import RenderActions, _renumber_scores_continuously
from score_trans.models.common.errors import RenderError
from score_trans.models.render.layout import (
    A4_UNITS_PER_MM,
    CSS_PX_PER_MM,
    PUBLICATION_ENGINE_VERSION,
)
from score_trans.models.score import (
    Beam,
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
    TupletSpan,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.render import (
    A4LayoutOptions,
    PublicationRenderService,
    RenderOptions,
)
from score_trans.services.render.engraving.beams import (  # noqa: E402
    _draw_explicit_beam_level,
    _draw_rhythm_lines,
    _draw_rhythm_run,
    _rhythm_line_base,
)
from score_trans.services.render.engraving.cells import _build_cells  # noqa: E402
from score_trans.services.render.engraving.fonts import (
    ACCIDENTAL_FONT_WEIGHT,
    font_registry,
    publication_text_font,
    publication_text_weight,
)
from score_trans.services.render.engraving.geometry import (
    measure_event_ink,  # noqa: E402
)
from score_trans.services.render.engraving.incremental import RenderPlanCache
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    PublicationPage,
    _Anchor,
    _Cell,
)
from score_trans.services.render.engraving.line_breaks import (  # noqa: E402
    _break_systems,
    _fixed_system_plan,
)
from score_trans.services.render.engraving.mark_layout import mark_layouts  # noqa: E402
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_lyric_event_bottom,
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
from score_trans.services.render.engraving.scene import (
    BBox,
    PublicationScene,
    SceneNode,
)
from score_trans.services.render.engraving.spacing import duration_spring
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_page_svg,
    render_jianpu_svg,
    render_score_page_svg,
    render_score_svg,
    render_scores_a4_pages,
    render_scores_a4_publication_pages,
)

from tests.fixtures.render_cases import (
    long_duration_score,
    overfull_tail_duration_score,
    staccato_score,
)


def _root(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def _translate(node: ET.Element) -> tuple[float, float]:
    match = re.search(r"translate\(([-\d.]+) ([-\d.]+)\)", node.attrib["transform"])
    assert match is not None
    return float(match.group(1)), float(match.group(2))


def _scale(node: ET.Element) -> float:
    match = re.search(r"scale\(([-\d.]+)", node.attrib["transform"])
    assert match is not None
    return abs(float(match.group(1)))


def _text_box(node: ET.Element) -> tuple[float, float, float, float]:
    x, y = _translate(node)
    match = re.search(r"scale\(([-\d.]+) ([-\d.]+)", node.attrib["transform"])
    assert match is not None
    horizontal_size = abs(float(match.group(1)))
    vertical_size = abs(float(match.group(2)))
    horizontal_scale = horizontal_size / vertical_size
    label = node.attrib["aria-label"]
    classes = node.attrib.get("class", "")
    font = publication_text_font(classes)
    weight = publication_text_weight(classes)
    left, top, right, bottom = font_registry().ink_bounds(
        label, vertical_size, weight, font=font
    )
    half_width = font_registry().measure(label, vertical_size, weight, font=font) / 2
    return (
        x + (left - half_width) * horizontal_scale,
        y + top,
        x + (right - half_width) * horizontal_scale,
        y + bottom,
    )


def _text_bbox(node: ET.Element) -> tuple[float, float, float, float]:
    left, top, right, bottom = _text_box(node)
    return left, top, right - left, bottom - top


def _bbox(node: ET.Element) -> tuple[float, float, float, float]:
    return tuple(float(value) for value in node.attrib["data-bbox"].split())  # type: ignore[return-value]


def _node_bbox(node: ET.Element) -> tuple[float, float, float, float]:
    if node.attrib.get("data-bbox"):
        return _bbox(node)
    if node.tag.endswith("circle"):
        cx = float(node.attrib["cx"])
        cy = float(node.attrib["cy"])
        radius = float(node.attrib["r"])
        return cx - radius, cy - radius, radius * 2, radius * 2
    raise AssertionError(f"unsupported node bbox: {node.tag}")


def _assert_horizontal_clearance(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    minimum: float = 0.0,
) -> None:
    left_x, _left_y, left_width, _left_height = left
    right_x, _right_y, _right_width, _right_height = right
    assert left_x + left_width + minimum <= right_x


def test_publication_renderer_is_the_only_engine() -> None:
    svg = render_jianpu_svg("title=春江\n1=C\n4/4\n1 2 3 4 |")

    root = _root(svg)
    assert root.attrib["data-render-engine"] == "publication"
    assert root.attrib["data-engine-version"] == PUBLICATION_ENGINE_VERSION
    assert "春江" in svg
    assert "<path" in svg


def test_score_meta_displays_the_default_tempo_when_text_omits_it() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 |"))
    meta = next(
        node for node in root.iter() if node.attrib.get("class") == "score-meta"
    )

    assert "♩=120" in meta.attrib["aria-label"]


def test_measure_level_tempo_renders_once_in_the_upper_annotation_band() -> None:
    score = parse_jianpu_score("tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 *2 |")
    score.measures[1].text_blocks.append(
        TextBlock("♩=80", role="expression", direction_kind="metronome")
    )
    root = _root(render_score_svg(score))
    tempo_marks = [
        node for node in root.iter() if node.attrib.get("class") == "tempo-mark"
    ]

    assert [node.attrib["aria-label"] for node in tempo_marks] == ["♩=80"]
    assert (
        len([node for node in root.iter() if node.attrib.get("aria-label") == "♩=80"])
        == 1
    )

    tempo_box = _text_bbox(tempo_marks[0])
    measure_number = next(
        node
        for node in root.iter()
        if node.attrib.get("class") == "measure-no"
        and node.attrib.get("aria-label") == "2"
    )
    repeat_count = next(
        node for node in root.iter() if node.attrib.get("class") == "repeat-count"
    )
    _assert_horizontal_clearance(_text_bbox(measure_number), tempo_box, 6)
    _assert_horizontal_clearance(tempo_box, _text_bbox(repeat_count), 6)


@pytest.mark.parametrize("token", ["0.", "0..", "0..."])
def test_dotted_quarter_rest_renders_as_one_zero(token: str) -> None:
    score = parse_jianpu_score(f"1=C\n4/4\n{token} |")

    assert len(score.measures) == 1
    assert score.measures[0].events[0].kind == "rest"
    assert score.measures[0].events[0].dotted == token.count(".")

    root = _root(render_score_svg(score))
    rests = [
        node for node in root.iter() if node.attrib.get("data-note-token") == token
    ]
    assert len(rests) == 1
    assert sum(
        node.get("class") == "rhythm-dot" for node in rests[0].iter()
    ) == token.count(".")
    assert not any(node.attrib.get("class") == "extension-line" for node in root.iter())
    assert (
        len([node for node in root.iter() if "measure" in node.attrib.get("class", "")])
        >= 2
    )


def test_w0_render_uses_current_meter_capacity() -> None:
    svg = render_jianpu_svg("1=C\n3/4\nw0 |")
    assert svg.count('aria-label="0"') == 3


def test_long_rests_render_as_repeated_zeros_without_extension_lines() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\nw0 | h0 3 4 |"))

    zeros = [
        node
        for node in root.iter()
        if node.attrib.get("class") == "note" and node.attrib.get("aria-label") == "0"
    ]
    assert len(zeros) == 6
    assert not any(node.attrib.get("class") == "extension-line" for node in root.iter())


def test_tremolo_mark_hugs_note_bottom_right() -> None:
    style = PublicationStyle()

    dashed = Event(
        kind="note",
        duration=Fraction(2),
        pitches=[JianpuPitch(3)],
        ornaments=["tremolo"],
    )
    root = _root(
        render_score_svg(
            JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[dashed])])
        )
    )
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    extension = next(
        node for node in root.iter() if node.attrib.get("class") == "extension-line"
    )
    mark = next(
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and node.attrib.get("data-mark") == "tremolo"
    )
    note_box = _bbox(note)
    mark_box = _bbox(mark)
    assert mark_box[0] <= float(extension.attrib["x1"])
    assert mark_box[0] >= note_box[0] + note_box[2]
    note_bottom = note_box[1] + note_box[3]
    mark_center = mark_box[1] + mark_box[3] / 2
    assert abs(mark_center - note_bottom) <= 1.0
    assert mark_box[1] + mark_box[3] > note_bottom

    underlined = Event(
        kind="note",
        duration=Fraction(1, 2),
        pitches=[JianpuPitch(3)],
        ornaments=["tremolo"],
    )
    root = _root(
        render_score_svg(
            JianpuScore(
                measures=[Measure("1", duration=Fraction(4), events=[underlined])]
            )
        )
    )
    note = next(node for node in root.iter() if node.attrib.get("class") == "note")
    beam = next(
        node for node in root.iter() if "duration-line" in node.attrib.get("class", "")
    )
    mark = next(
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and node.attrib.get("data-mark") == "tremolo"
    )
    note_box = _bbox(note)
    mark_box = _bbox(mark)
    assert mark_box[0] >= note_box[0] + note_box[2]
    note_bottom = note_box[1] + note_box[3]
    assert abs(mark_box[1] + mark_box[3] / 2 - note_bottom) <= 1.0
    beam_top = float(beam.attrib["y1"]) - float(beam.attrib["stroke-width"]) / 2
    assert mark_box[1] + mark_box[3] < beam_top

    chord = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(5), JianpuPitch(3), JianpuPitch(1)],
        ornaments=["tremolo"],
    )
    marks = mark_layouts(chord, style)
    tremolo_marks = [mark for mark in marks if mark.mark_id == "tremolo"]
    rows = pitch_layouts(chord, style)
    assert len(tremolo_marks) == len(rows) == 3
    for mark, row in zip(tremolo_marks, rows, strict=True):
        assert mark.ink_box.left >= row.note_box.right
        assert (
            abs((mark.ink_box.top + mark.ink_box.bottom) / 2 - row.note_box.bottom)
            <= 1.0
        )


def test_hidden_rest_is_not_rendered_in_svg() -> None:
    score = JianpuScore(target_key="C", source_key="C", beats=4, beat_type=4)
    score.measures.append(
        Measure(
            source_number="1",
            duration=Fraction(4, 1),
            events=[
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(1)],
                ),
                Event(kind="rest", duration=Fraction(1, 1), hidden=True),
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(3)],
                ),
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(4)],
                ),
            ],
        )
    )

    root = _root(render_score_svg(score))
    tokens = {node.attrib.get("data-note-token") for node in root.iter()}
    assert "0" not in tokens
    assert "1" in tokens and "3" in tokens and "4" in tokens


def test_batch_measure_numbers_start_at_requested_number_after_reordering() -> None:
    pages = [
        parse_jianpu_score("1=C\n4/4\n1 2 3 4 |"),
        parse_jianpu_score("1=C\n4/4\n5 6 7 1 |"),
    ]

    _renumber_scores_continuously(pages, initial_measure_number=5)

    assert [page.measures[0].display_number for page in pages] == [5, 6]


def test_render_options_emit_requested_initial_measure_number() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")

    pages = render_scores_a4_pages([score], RenderOptions(initial_measure_number=5))

    assert 'aria-label="5"' in pages[0].svg


def test_playback_and_source_contract_is_preserved() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 [3+5] 0 q6 |")
    score.measures[0].events[0].source_ids = ["s1:i10"]
    score.measures[0].events[0].source_roles = {"note": ["s1:i10"]}
    svg = render_score_svg(score)
    root = _root(svg)
    groups = [
        node for node in root.iter() if "playback-note" in node.attrib.get("class", "")
    ]

    assert [node.attrib["data-note-index"] for node in groups] == ["0", "1", "2"]
    assert groups[1].attrib["data-note-token"] == "[3+5]"
    assert groups[0].attrib["data-source-ids"] == "s1:i10"
    assert groups[0].attrib["data-source-role-note"] == "s1:i10"
    assert len(groups[0].attrib["data-bbox"].split()) == 4


def test_rhythm_pitch_and_chord_features_are_visible() -> None:
    svg = render_jianpu_svg("1=C\n4/4\nq#1' [1+3+5] 2.. 4--- |")

    assert 'class="accidental"' in svg
    assert 'class="octave-dot"' in svg
    assert 'class="duration-line beam-line"' in svg
    assert 'class="rhythm-dot"' in svg
    assert 'class="extension-line"' in svg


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


@pytest.mark.parametrize("source_split", [None, False, True])
def test_sextuplet_respects_its_beam_group_across_a_beat(
    source_split: bool | None,
) -> None:
    ordinary = [
        Event("note", Fraction(1, 4), [JianpuPitch(4)], start=Fraction(i, 4))
        for i in (0, 1, 6, 7, 8, 9, 10, 11)
    ]
    triplet = [
        Event(
            "note",
            Fraction(1, 6),
            [JianpuPitch(3)],
            start=Fraction(1, 2) + Fraction(i, 6),
            tuplet_id="six",
            tuplet_count=6,
            tuplet_index=i,
        )
        for i in range(6)
    ]
    if source_split is not None:
        statuses = (
            ("begin", "continue", "end", "begin", "continue", "end")
            if source_split
            else ("begin", "continue", "continue", "continue", "continue", "end")
        )
        for event, status in zip(triplet, statuses, strict=True):
            event.beams = [Beam("1", status), Beam("2", status)]
    events = sorted(ordinary + triplet, key=lambda event: event.start)
    anchors = [
        _Anchor(i * 30.0, 70.0, BBox(0, 0, 0, 0), event)
        for i, event in enumerate(events)
    ]
    scene = PublicationScene(500, 140, 0)
    _draw_rhythm_lines(
        scene,
        anchors,
        style=PublicationStyle(break_beams_at_beat=True),
        beat_boundaries=[Fraction(i) for i in range(4)],
    )
    spans = [
        (float(node.attrs["x1"]), float(node.attrs["x2"]))
        for node in scene.nodes
        if node.attrs.get("class") == "duration-line beam-line"
    ]
    # Each level has three ordinary runs. The six notes have one run
    # unless the input explicitly supplies two, even within the same tuplet.
    assert len(spans) == (10 if source_split else 8)
    assert sum(start < 135 < end for start, end in spans) == (0 if source_split else 2)
    assert not any(start < 285 < end for start, end in spans)


def test_svg_hides_wedge_endpoints_without_removing_musicxml_directions() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes><divisions>1</divisions></attributes>
        <direction><direction-type><wedge type="crescendo" number="2"/></direction-type></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
        <direction><direction-type><wedge type="continue" number="2"/></direction-type></direction>
        <note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
        <direction><direction-type><wedge type="stop" number="2"/></direction-type></direction>
        <direction><direction-type><words>wedge stop</words></direction-type></direction>
      </measure></part>
    </score-partwise>
    """
    scores = musicxml_to_scores(xml)
    page = render_scores_a4_pages(scores)[0]
    annotations = [
        node.attrib["aria-label"]
        for node in _root(page.svg).iter()
        if node.get("class") == "annotation"
    ]
    assert "cresc." in annotations
    assert "wedge continue" not in annotations
    assert annotations.count("wedge stop") == 1  # The explicit words are kept.
    exported = ET.fromstring(scores_to_musicxml(scores))
    assert [wedge.attrib for wedge in exported.findall(".//wedge")] == [
        {"type": "crescendo", "number": "2"},
        {"type": "continue", "number": "2"},
        {"type": "stop", "number": "2"},
    ]


def test_live_render_follows_break_beams_option() -> None:
    """即时渲染（render_score_svg 路径）随 RenderOptions.break_beams_at_beat 生效。"""
    score = parse_jianpu_score("1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1 |")

    off_svg = render_score_svg(score, RenderOptions(break_beams_at_beat=False))
    on_svg = render_score_svg(score, RenderOptions(break_beams_at_beat=True))

    off_root = _root(off_svg)
    on_root = _root(on_svg)
    off_beams = [
        node
        for node in off_root.iter()
        if "duration-line" in node.attrib.get("class", "")
    ]
    on_beams = [
        node
        for node in on_root.iter()
        if "duration-line" in node.attrib.get("class", "")
    ]
    assert len(off_beams) == 1
    assert len(on_beams) == 4


def test_simultaneous_independent_voices_remain_distinct_and_do_not_overlap() -> None:
    """复调小节的多 voice 渲染为上下两排：垂直分离、同 onset 水平对齐。"""
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            start=Fraction(0),
            voice="1",
            source_ids=["voice-1"],
        ),
        Event(
            kind="rest",
            duration=Fraction(1, 2),
            start=Fraction(0),
            voice="2",
            source_ids=["voice-2"],
        ),
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=events)])

    root = _root(render_score_svg(score))
    anchors = [
        node for node in root.iter() if "source-anchor" in node.attrib.get("class", "")
    ]
    by_source = {
        node.attrib["data-source-ids"]: [
            float(value) for value in node.attrib["data-bbox"].split()
        ]
        for node in anchors
    }

    assert set(by_source) == {"voice-1", "voice-2"}
    v1_box = by_source["voice-1"]
    v2_box = by_source["voice-2"]
    # 垂直分离：voice 2 排在 voice 1 下方
    assert v2_box[1] > v1_box[1]
    # 同一 onset 水平对齐（比较中心点：不同字形的 ink 左边缘本就不同）
    assert v1_box[0] + v1_box[2] / 2 == pytest.approx(
        v2_box[0] + v2_box[2] / 2, abs=1.0
    )
    # 小节线延伸到下排声线之下
    barlines = [
        node
        for node in root.iter()
        if node.tag.endswith("line") and "measure" in node.attrib.get("class", "")
    ]
    assert barlines
    bar_bottom = max(float(node.attrib["y2"]) for node in barlines)
    assert bar_bottom >= v2_box[1]


@pytest.mark.parametrize("repeat_end", [False, True])
def test_polyphonic_measure_renders_two_lanes_with_aligned_onsets(
    repeat_end: bool,
) -> None:
    """休止加和弦与低音各占一行，右端保留两条小节线之间的留白。"""
    events = [
        # lane 1：四分休止 + 三个四分音符
        Event(kind="rest", duration=Fraction(1), start=Fraction(0), voice="1"),
        *[
            Event(
                kind="note",
                duration=Fraction(1),
                pitches=[JianpuPitch(1), JianpuPitch(3)],
                start=Fraction(index),
                voice="1",
                source_ids=[f"chord-{index}"],
            )
            for index in (1, 2, 3)
        ],
        # lane 2：全音符（低音）
        Event(
            kind="note",
            duration=Fraction(4),
            pitches=[JianpuPitch(1, octave=-1)],
            start=Fraction(0),
            voice="2",
            source_ids=["bass"],
        ),
    ]
    score = JianpuScore(
        part_name="Piano",
        measures=[
            Measure("1", duration=Fraction(4), events=events, repeat_end=repeat_end)
        ],
    )

    root = _root(render_score_svg(score))
    anchors = [
        node for node in root.iter() if "source-anchor" in node.attrib.get("class", "")
    ]
    by_source = {
        node.attrib["data-source-ids"]: [
            float(value) for value in node.attrib["data-bbox"].split()
        ]
        for node in anchors
        if node.attrib.get("data-source-ids")
    }
    assert set(by_source) == {"chord-1", "chord-2", "chord-3", "bass"}
    lane1_y = by_source["chord-1"][1]
    bass_box = by_source["bass"]
    # 垂直分离
    assert bass_box[1] > lane1_y
    # 全音符的起始 onset（0）与 lane 1 的休止符同 x：休止符没有 source_ids，
    # 用 lane 1 第一个和弦（onset 1）验证 x 单调递增即可
    assert by_source["chord-1"][0] < by_source["chord-2"][0] < by_source["chord-3"][0]
    barline_class = "repeat-barline" if repeat_end else "terminal-barline"
    barlines = [
        node for node in root.iter() if barline_class in node.attrib.get("class", "")
    ]
    right_x = max(float(node.attrib["x1"]) for node in barlines)
    segments = sorted(
        (float(node.attrib["y1"]), float(node.attrib["y2"]))
        for node in barlines
        if float(node.attrib["x1"]) == right_x
    )
    assert len(segments) == 2
    assert segments[0][1] < segments[1][0]
    if repeat_end:
        dots = [
            float(node.attrib["cy"])
            for node in root.iter()
            if node.attrib.get("class") == "repeat-dot"
        ]
        assert len(dots) == 4
        assert all(
            sum(top <= dot <= bottom for dot in dots) == 2 for top, bottom in segments
        )
    for segment, source in zip(segments, ("chord-1", "bass"), strict=True):
        anchor = next(
            node for node in anchors if node.attrib.get("data-source-ids") == source
        )
        baseline = max(
            _translate(note)[1] for note in anchor if note.attrib.get("class") == "note"
        )
        assert segment[0] <= baseline <= segment[1]
    assert any(node.attrib.get("class") == "system-connector" for node in root.iter())
    bracket = next(
        node
        for node in root.iter()
        if "system-bracket" in node.attrib.get("class", "").split()
    )
    assert bracket.attrib["fill"] == "#171717"
    assert bracket.attrib["d"].endswith("Z")


def test_row_end_omits_barline_segment_for_unused_voice() -> None:
    def note(voice: str) -> Event:
        return Event(
            "note", Fraction(4), [JianpuPitch(3)], start=Fraction(0), voice=voice
        )

    score = JianpuScore(
        measures=[
            Measure("1", events=[note("1"), note("2"), note("3")]),
            Measure("2", events=[note("1"), note("3")], new_system=True),
        ]
    )
    root = _root(render_score_svg(score))
    terminal = [
        node
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]
    assert len(terminal) == 4
    assert len({(node.get("y1"), node.get("y2")) for node in terminal}) == 2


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


def _intrinsic_measure_width(measure: Measure, style: PublicationStyle) -> float:
    return _build_cells([[JianpuScore(measures=[measure])]], style)[0].width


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


def _boundary_within_ratio(
    events: list[Event],
    measure: Measure,
    left: float,
    right: float,
    style: PublicationStyle,
    boundary_indices: set[int],
) -> float:
    centers = _event_positions(events, left, right, measure, style)
    gaps = [end - start for start, end in pairwise(centers)]
    boundary = [gaps[index] for index in boundary_indices]
    within = [gap for index, gap in enumerate(gaps) if index not in boundary_indices]
    return (sum(boundary) / len(boundary)) / (sum(within) / len(within))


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


def test_adjacent_triplets_align_across_measures_in_the_same_lane() -> None:
    score = parse_jianpu_score("1=C\n2/4\n$333$ $333$ | $333$ $333$ |")
    page = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(measures_per_system=4)
    )[0]
    brackets = [
        _bbox(node)
        for node in _root(page.svg).iter()
        if node.get("class") == "tuplet-bracket"
    ]
    assert len(brackets) == 4
    assert [box[1] for box in brackets] == pytest.approx([brackets[0][1]] * 4)


def test_triplet_brackets_clear_high_dots_and_the_upper_voice() -> None:
    upper = Event(
        kind="note",
        duration=Fraction(2),
        start=Fraction(0),
        pitches=[JianpuPitch(3, octave=-2)],
        voice="1",
    )
    lower = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            start=Fraction(index, 3),
            pitches=[JianpuPitch(2, octave=1 if index < 3 else 2)],
            voice="2",
            tuplet_id=f"group-{index // 3}",
            tuplet_count=3,
        )
        for index in range(6)
    ]
    score = JianpuScore(
        measures=[Measure("1", duration=Fraction(2), events=[upper, *lower])]
    )
    root = _root(render_score_svg(score))
    brackets = [
        _bbox(node) for node in root.iter() if node.get("class") == "tuplet-bracket"
    ]
    notes = [
        _bbox(node)
        for node in root.iter()
        if "playback-note" in (node.get("class") or "").split()
    ]
    assert len(brackets) == 2
    assert brackets[0][1] > notes[0][1] + notes[0][3]
    for index, box in enumerate(brackets):
        assert box[1] + box[3] < min(
            note[1] for note in notes[1 + index * 3 : 4 + index * 3]
        )


def test_triplet_bracket_keeps_clear_of_a_slur_over_the_same_notes() -> None:
    score = parse_jianpu_score("1=C\n2/4\n($333$) $333$ |")
    root = _root(render_score_svg(score))
    brackets = [
        _bbox(node) for node in root.iter() if node.get("class") == "tuplet-bracket"
    ]
    slur = next(_bbox(node) for node in root.iter() if node.get("class") == "slur")
    assert len(brackets) == 2
    bracket = brackets[0]
    assert bracket[1] + bracket[3] < slur[1] or slur[1] + slur[3] < bracket[1]


def test_nested_tuplet_spans_render_one_bracket_per_span() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            start=Fraction(index, 3),
            pitches=[JianpuPitch(index + 1)],
            tuplet_id="outer",
            tuplet_count=3,
            tuplet_index=index,
            tuplet_spans=[
                TupletSpan("outer", start=index == 0, stop=index == 2),
                TupletSpan("inner", start=index == 0, stop=index == 2),
            ],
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

    assert len(brackets) == 2
    assert (
        len(
            {
                re.search(r"M [-\d.]+ ([-\d.]+)", node.attrib["d"]).group(1)
                for node in brackets
            }
        )
        == 2
    )  # type: ignore[union-attr]


def test_tuplet_spans_without_primary_id_still_render_a_bracket() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 3),
            start=Fraction(index, 3),
            pitches=[JianpuPitch(index + 1)],
            tuplet_spans=[TupletSpan("span-only", start=index == 0, stop=index == 2)],
        )
        for index in range(3)
    ]
    root = _root(
        render_score_svg(
            JianpuScore(measures=[Measure("1", duration=Fraction(1), events=events)])
        )
    )

    assert any(node.attrib.get("class") == "tuplet-bracket" for node in root.iter())


def test_cross_measure_tuplet_brackets_mark_continuation_segments() -> None:
    first = Event(
        kind="note",
        duration=Fraction(1, 3),
        pitches=[JianpuPitch(3)],
        tuplet_id="cross",
        tuplet_count=3,
        tuplet_start=True,
        tuplet_spans=[TupletSpan("cross", start=True)],
    )
    second = Event(
        kind="note",
        duration=Fraction(1, 3),
        pitches=[JianpuPitch(4)],
        tuplet_id="cross",
        tuplet_count=3,
        tuplet_spans=[TupletSpan("cross")],
    )
    third = Event(
        kind="note",
        duration=Fraction(1, 3),
        pitches=[JianpuPitch(5)],
        tuplet_id="cross",
        tuplet_count=3,
        tuplet_stop=True,
        tuplet_spans=[TupletSpan("cross", stop=True)],
    )
    pages = render_scores_a4_pages(
        [
            JianpuScore(
                measures=[Measure("1", duration=Fraction(1, 3), events=[first])]
            ),
            JianpuScore(
                measures=[Measure("2", duration=Fraction(2, 3), events=[second, third])]
            ),
        ]
    )
    brackets = [
        node
        for page in pages
        for node in _root(page.svg).iter()
        if node.attrib.get("class") == "tuplet-bracket"
    ]

    assert len(brackets) == 2
    assert {node.attrib.get("data-continuation") for node in brackets} == {
        "start",
        "end",
    }


def test_dense_tuplet_measures_are_not_overpacked_on_the_same_row() -> None:
    measures: list[Measure] = []
    for measure_index in range(4):
        events = [
            Event(
                kind="note",
                duration=Fraction(1, 3),
                pitches=[JianpuPitch(index % 7 + 1)],
                start=Fraction(index, 3),
                tuplet_id=f"m{measure_index}-g{index // 6}",
                tuplet_count=6,
                articulations=["accent"],
            )
            for index in range(18)
        ]
        measures.append(
            Measure(str(measure_index + 1), duration=Fraction(6), events=events)
        )
    pages = render_scores_a4_pages([JianpuScore(measures=measures)])
    assert len(pages) == 1
    root = _root(pages[0].svg)
    boxes = sorted(
        json.loads(root.attrib["data-measure-edit-boxes"]), key=lambda box: box["index"]
    )
    rows = 1 + sum(right["x"] <= left["x"] for left, right in pairwise(boxes))
    assert len(boxes) == 4
    assert rows <= 2


def test_measure_numbers_align_over_barlines_beside_tall_chord() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n1 2 3 4 & w1, | w[7''+5'+3+1,] & w2, | 1 2 3 4 & w3, |"
    )
    score.measures[1].events[0].articulations = ["fermata"]
    root = _root(render_score_svg(score))
    numbers = [n for n in root.iter() if n.get("class") == "measure-no"]
    connector = next(n for n in root.iter() if n.get("class") == "system-connector")
    bars = sorted(
        {float(n.get("x1")) for n in root.iter() if n.get("class") == "measure"}
    )
    baseline = _translate(numbers[0])[1]
    for number, x in zip(numbers, [float(connector.get("x1")), *bars[:2]], strict=True):
        left, _, width, _ = _bbox(number)
        assert left + width / 2 == pytest.approx(x, abs=0.01)
        assert _translate(number)[1] == pytest.approx(baseline)
    chord_measure = next(n for n in root.iter() if n.get("data-measure-key") == "0:1")
    note_left = min(
        _bbox(n)[0] for n in chord_measure.iter() if n.get("class") == "note"
    )
    left, _, width, _ = _bbox(numbers[1])
    assert left + width < note_left


def test_measure_attributes_only_render_when_key_or_meter_changes() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 | 2 | 3 |")
    score.measures[2].target_key = "G"

    svg = render_score_svg(score)

    assert svg.count('class="measure-attribute"') == 1


@pytest.mark.parametrize("different_key", [False, True])
def test_measure_attribute_rows_are_aligned_and_shared_once(
    different_key: bool,
) -> None:
    scores = [
        replace(
            parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 | 1 2 3 4 |"),
            part_index=index,
            part_count=3,
            part_name=f"Part {index + 1}",
        )
        for index in range(3)
    ]
    for score in scores:
        score.measures[1].beats_per_measure = 3
        score.measures[2].target_key = "G"
    if different_key:
        scores[2].measures[2].target_key = "F"

    renderer = PublicationRenderer(PublicationStyle(measures_per_system=4))
    cache = RenderPlanCache()
    page = renderer.render_scores(scores, out_cache=cache)[0]
    cached = renderer.render_scores(scores, plan_cache=cache)[0]
    assert cached.svg == page.svg
    root = _root(page.svg)
    attributes = {}
    for group in root.iter():
        key = group.get("data-measure-key")
        if key is not None:
            for node in group:
                if node.get("class") == "measure-attribute":
                    attributes[key] = node
    expected = {"0:1": "3/4", "0:2": "1=G  4/4"}
    if different_key:
        expected.update({"1:2": "1=G", "2:2": "1=F"})
    assert {key: node.get("aria-label") for key, node in attributes.items()} == expected

    first, second = attributes["0:1"], attributes["0:2"]
    assert _translate(first)[1] == _translate(second)[1]
    numbers = [node for node in root.iter() if node.get("class") == "measure-no"]
    assert max(_bbox(node)[1] + _bbox(node)[3] for node in (first, second)) < min(
        _bbox(node)[1] for node in numbers
    )
    assert not any(
        "measure-attribute" in issue["classes"] for issue in page.scene.geometry_issues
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
            part_name="Voice",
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


def test_chord_accidentals_keep_their_pitch_source_ids_after_pitch_sorting() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(
                1,
                accidental=Fraction(-1),
                source_id="note-low",
                accidental_source_id="accidental-low",
            ),
            JianpuPitch(
                6,
                accidental=Fraction(1),
                source_id="note-high",
                accidental_source_id="accidental-high",
            ),
        ],
        source_roles={
            "note": ["note-low", "note-high"],
            "accidental": ["accidental-low", "accidental-high"],
        },
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    root = _root(render_score_svg(score))
    accidentals = {
        node.attrib["aria-label"]: node.attrib["data-source-ids"]
        for node in root.iter()
        if node.attrib.get("class") == "accidental"
    }

    assert accidentals == {"♭": "accidental-low", "♯": "accidental-high"}


def test_event_dynamic_is_not_rendered_again_as_measure_text() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        dynamic="f",
    )
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[event],
        text_blocks=[TextBlock("f", role="expression")],
    )

    svg = render_score_svg(JianpuScore(measures=[measure]))

    assert svg.count('class="dynamic"') == 1


def test_dynamic_mark_clears_low_octave_chord_attachments() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(2),
            JianpuPitch(5),
            JianpuPitch(2, octave=-1),
            JianpuPitch(5, octave=-1),
        ],
        dynamic="f",
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    dynamic = next(
        node for node in root.iter() if node.attrib.get("class") == "dynamic"
    )
    dynamic_box = _bbox(dynamic)
    lowest_octave_dot_bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    )

    assert (
        dynamic_box[1] - lowest_octave_dot_bottom
        >= PublicationStyle().dynamic_clearance - 0.1
    )


def test_dynamic_uses_engraved_glyph_and_clears_digit_ink() -> None:
    score = parse_jianpu_score("4/4\n\\p 1 \\f 2 \\pp 3 \\ff 4 |")
    renderer = PublicationRenderer(PublicationStyle())
    cache = RenderPlanCache()
    page = renderer.render_scores([score], out_cache=cache)[0]
    cache.page_svgs.clear()
    assert renderer.render_scores([score], plan_cache=cache)[0].svg == page.svg
    root = _root(page.svg)
    for mark, expected in zip(
        (node for node in root.iter() if node.get("class") == "dynamic"),
        ("p", "f", "pp", "ff"),
        strict=True,
    ):
        assert mark.get("aria-label") == expected
        assert mark.get("data-font-face") == "music"
        assert len(mark.findall("svg:path", {"svg": "http://www.w3.org/2000/svg"})) == 1
        assert mark.findtext("{http://www.w3.org/2000/svg}text") == expected
        parent = next(node for node in root.iter() if mark in list(node))
        note = next(node for node in parent if node.get("class") == "note")
        left, top, width, _height = _bbox(mark)
        _note_left, note_top, _note_width, note_height = _bbox(note)
        assert top - note_top - note_height == pytest.approx(
            PublicationStyle().dynamic_digit_clearance, abs=0.1
        )
        assert left + width / 2 == pytest.approx(_translate(note)[0], abs=0.1)


def test_tie_clears_wide_dynamic_at_its_start() -> None:
    root = _root(render_jianpu_svg("4/4\n\\fff q1~ ~q1 2 3 4 |"))
    mark = next(node for node in root.iter() if node.get("class") == "dynamic")
    tie = next(node for node in root.iter() if node.get("class") == "tie")
    _left, top, _width, _height = _bbox(mark)
    _, tie_top, _, tie_height = _bbox(tie)
    assert tie_top + tie_height < top


@pytest.mark.parametrize(
    ("token", "mark_id"),
    [("^>", "accent"), ("^.", "staccato"), ("^f", "fermata"), ("^r", "trill-mark")],
)
@pytest.mark.parametrize("at_start", [True, False])
def test_arc_stays_level_and_clears_an_adjacent_mark(
    token: str, mark_id: str, at_start: bool
) -> None:
    body = f"{token} (3 4) |" if at_start else f"(3 {token} 4) |"
    root = _root(render_jianpu_svg(f"1=C\n2/4\n{body}"))
    arc = next(node for node in root.iter() if node.get("class") == "slur")
    mark = next(
        node
        for node in root.iter()
        if node.get("data-mark") == mark_id
        and "performance-mark" in node.get("class", "").split()
    )
    x1, y1, _, _, _, _, x2, y2, *_ = [
        float(value) for value in re.findall(r"[-\d.]+", arc.attrib["d"])
    ]
    assert y1 == pytest.approx(y2, abs=0.6)
    mark_x, mark_y, mark_w, mark_h = _bbox(mark)
    if at_start:
        assert mark_x + mark_w < x1
    else:
        assert mark_x > x2
    assert abs(mark_y + mark_h - (y1 if at_start else y2)) < 8


def test_dynamic_stays_next_to_beamed_note_in_upper_voice() -> None:
    score = parse_jianpu_score("4/4\n\\p q1 q2 3 4 5 & w6, |")
    root = _root(render_score_svg(score))
    mark = next(node for node in root.iter() if node.get("class") == "dynamic")
    parent = next(node for node in root.iter() if mark in list(node))
    note = next(node for node in parent if node.get("class") == "note")
    note_x = _translate(note)[0]
    beam = next(
        node
        for node in root.iter()
        if "beam-line" in node.get("class", "").split()
        and float(node.get("x1", 0)) <= note_x <= float(node.get("x2", 0))
    )
    beam_bottom = float(beam.attrib["y1"]) + float(beam.attrib["stroke-width"]) / 2
    mark_top = _bbox(mark)[1]
    assert mark_top - beam_bottom == pytest.approx(
        PublicationStyle().dynamic_clearance, abs=0.15
    )


def test_dynamic_stays_close_when_lower_lane_is_empty_in_its_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 & w6, | q[2,+6,,] s0 s0 0 h0 |")
    score.measures[1].events[0].dynamic = "p"
    root = _root(render_score_svg(score))
    measure = next(
        node for node in root.iter() if node.get("data-measure-key") == "0:1"
    )
    dynamic = next(node for node in measure.iter() if node.get("class") == "dynamic")
    event = next(
        node for node in measure.iter() if node.get("data-note-token") == "q[2,+6,,]"
    )
    bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in event.iter()
        if node.get("class") == "octave-dot"
    )
    assert _bbox(dynamic)[1] - bottom == pytest.approx(
        PublicationStyle().dynamic_clearance, abs=0.1
    )


def test_event_lyric_clears_low_octave_chord_attachments() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(2), JianpuPitch(5), JianpuPitch(2, octave=-1)],
        lyric="春",
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    lyric = next(node for node in root.iter() if node.attrib.get("class") == "lyric")
    lyric_box = _text_box(lyric)
    lowest_octave_dot_bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    )

    assert lyric_box[1] >= lowest_octave_dot_bottom + 6


def test_event_lyric_is_not_rendered_again_from_measure_text_block() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        lyric="春",
    )
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[event],
        text_blocks=[TextBlock("春", role="lyric", start=Fraction(0))],
    )

    root = _root(render_score_svg(JianpuScore(measures=[measure])))

    assert (
        sum(
            1
            for node in root.iter()
            if node.attrib.get("class") == "lyric"
            and node.attrib.get("aria-label") == "春"
        )
        == 1
    )


def test_timed_lyrics_are_not_duplicated_by_event_lyrics() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: q就 q老 q师 q老 q师/")

    root = _root(render_score_svg(score))
    lyrics = [node for node in root.iter() if node.attrib.get("class") == "lyric"]

    assert [node.attrib["aria-label"] for node in lyrics] == [
        "就",
        "老",
        "师",
        "老",
        "师",
    ]


def test_oversized_lyric_reports_measure_instead_of_rendering_overflow() -> None:
    event = Event("note", Fraction(1), [JianpuPitch(3)], lyric="超长歌词" * 100)
    measure = Measure("1", duration=Fraction(4), events=[event])
    with pytest.raises(RenderError, match="第 1 小节.*超出页面"):
        PublicationRenderer(
            PublicationStyle(page_width=400, margin_left=40, margin_right=40)
        ).render_scores([JianpuScore(measures=[measure])])


def test_spanners_tuplets_marks_and_lyrics_are_rendered() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$^.1 2 3$ 4~ | ~4 (5 6) |\n/L: 春 江 花 月/")
    score.measures[0].events[0].dynamic = "mf"
    score.measures[0].repeat_start = True
    score.measures[1].repeat_end = True
    score.measures[1].ending_start = "1"
    svg = render_score_svg(score)

    assert 'class="tuplet-bracket"' in svg
    assert 'class="tuplet-number"' in svg
    assert 'class="tie"' in svg
    assert 'class="slur"' in svg
    assert 'data-mark="staccato"' in svg
    assert 'class="dynamic"' in svg
    assert 'class="lyric"' in svg
    assert 'class="repeat-dot"' in svg
    assert 'class="ending-line"' in svg


def test_measure_repeat_count_is_rendered() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 *3 |"))

    repeat_counts = [
        node.attrib.get("aria-label")
        for node in root.iter()
        if node.attrib.get("class") == "repeat-count"
    ]

    assert repeat_counts == ["*3"]


def test_measure_repeat_count_after_barline_is_rendered() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 | *2"))

    repeat_counts = [
        node.attrib.get("aria-label")
        for node in root.iter()
        if node.attrib.get("class") == "repeat-count"
    ]

    assert repeat_counts == ["*2"]


def _ending_nodes(root: ET.Element, class_name: str) -> list[ET.Element]:
    return [node for node in root.iter() if node.attrib.get("class") == class_name]


def test_ending_house_bracket_spans_measures_with_hooks() -> None:
    root = _root(
        render_jianpu_svg(
            "1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 | 2 3 4 5 :| {2.} 7 1' 2' 1' |",
            RenderOptions(width=1040),
        )
    )

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")
    labels = [
        node.attrib.get("aria-label")
        for node in _ending_nodes(root, "annotation")
        if (node.attrib.get("aria-label") or "").endswith(".")
    ]
    # 两栋房子各一条横线 + 一对竖钩；编号按印刷样式显示为 1. / 2.
    assert len(lines) == 2
    assert len(hooks) == 4
    assert labels == ["1.", "2."]
    # 1 房子跨两个小节，横线必须明显长过 2 房子（一个小节）
    house1 = float(lines[0].attrib["x2"]) - float(lines[0].attrib["x1"])
    house2 = float(lines[1].attrib["x2"]) - float(lines[1].attrib["x1"])
    assert house1 > house2 * 1.5


def test_ending_house_continues_across_systems() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n{1.} 1 2 3 4 | 2 3 4 5 | 3 4 5 6 | {.} 4 5 6 7 |"
    )
    score.measures[1].new_system = True
    root = _root(render_score_svg(score))

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")
    labels = [
        node.attrib.get("aria-label")
        for node in _ending_nodes(root, "annotation")
        if (node.attrib.get("aria-label") or "").endswith(".")
    ]
    # 跨系统截断续接：两条横线、编号在新系统重标；
    # 前一段只有左钩（系统边界开口），第二段达到两小节上限时也保持开口。
    assert len(lines) == 2
    assert labels == ["1.", "1."]
    assert len(hooks) == 1


def test_ending_house_discontinue_has_no_right_hook() -> None:
    score = parse_jianpu_score("1=C\n4/4\n{1.} 1 2 3 4 | 2 3 4 5 |")
    # MusicXML discontinue：开口结束（文本写不出的情形，直接构造模型）
    score.measures[1].ending_stop = None
    score.measures[1].ending_discontinue = "1"
    root = _root(render_score_svg(score))

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")

    assert len(lines) == 1
    assert len(hooks) == 1


@pytest.mark.parametrize("unclosed", [False, True])
def test_ending_house_bracket_is_limited_to_two_measures(unclosed: bool) -> None:
    actual = parse_jianpu_score("1=C\n4/4\n1 | 2 | {1.} 3 | 4 | 5 |")
    expected = parse_jianpu_score("1=C\n4/4\n1 | 2 | {1.} 3 | 4 | 5 |")
    expected.measures[3].ending_stop = "1"
    expected.measures[-1].ending_stop = None
    if unclosed:
        # MusicXML 可能只有 ending start；不能因为缺少 stop 就延伸到谱尾。
        actual.measures[-1].ending_stop = None

    actual_root = _root(render_score_svg(actual))
    expected_root = _root(render_score_svg(expected))
    actual_line = _ending_nodes(actual_root, "ending-line")[0]
    expected_line = _ending_nodes(expected_root, "ending-line")[0]

    assert actual_line.attrib["x1"] == expected_line.attrib["x1"]
    assert actual_line.attrib["x2"] == expected_line.attrib["x2"]
    # 截断处表示房子仍延续，只画左钩，不能在第二小节末尾收右钩。
    assert len(_ending_nodes(actual_root, "ending-hook")) == 1
    assert len(_ending_nodes(expected_root, "ending-hook")) == 2


def test_unknown_musicxml_mark_uses_text_fallback() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        technical=["future-technique"],
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    assert "future-technique" in render_score_svg(score)


def test_generated_full_measure_rest_is_expanded_visually() -> None:
    rest = Event(kind="rest", duration=Fraction(4), generated=True)
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[rest])])
    svg = render_score_svg(score)

    assert svg.count('aria-label="0"') == 4


def test_a4_pages_are_deterministic_and_report_source_ranges() -> None:
    first = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1' |")
    second = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    for measure in first.measures:
        measure.source_page_index = 0
    for measure in second.measures:
        measure.source_page_index = 1
    pages1 = render_scores_a4_pages([first, second])
    pages2 = render_scores_a4_pages([first, second])

    assert [hashlib.sha256(page.svg.encode()).hexdigest() for page in pages1] == [
        hashlib.sha256(page.svg.encode()).hexdigest() for page in pages2
    ]
    assert pages1[0].measure_ranges[0].source_page_index == 0
    assert {item.source_page_index for item in pages1[0].measure_ranges} == {0, 1}


def test_manual_system_and_page_breaks_are_honored() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 1 2 3 4 |")
    score.measures[1].new_system = True
    score.measures[2].new_page = True

    pages = render_scores_a4_pages([score])

    assert len(pages) >= 2


def test_slur_continues_across_system_break() -> None:
    score = parse_jianpu_score("1=C\n4/4\n(1 2 | 3 4) |")
    score.measures[1].new_system = True
    root = _root(render_scores_a4_pages([score])[0].svg)
    slurs = [node for node in root.iter() if node.attrib.get("class") == "slur"]

    assert len(slurs) == 2
    assert {node.attrib.get("data-continuation") for node in slurs} == {"end", "start"}


def test_multi_part_system_contains_all_parts_and_aligned_bars() -> None:
    high = parse_jianpu_score("1=C\n4/4\n1 2 | 3 4 |")
    low = parse_jianpu_score("1=C\n4/4\n5 6 | 7 1 |")
    high.part_index, high.part_count, high.part_name = 0, 2, "高声部"
    low.part_index, low.part_count, low.part_name = 1, 2, "低声部"

    pages = render_scores_a4_pages([high, low])

    assert len(pages) == 1
    assert "高声部" in pages[0].svg
    assert "低声部" in pages[0].svg
    # The middle barline is drawn separately on each single-line staff.
    assert pages[0].svg.count('class="measure"') == 2


def test_page_number_offset_is_applied_to_rendered_pages() -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + " 1 |" * 20)
    score.measures[5].new_page = True
    pages = PublicationRenderer(PublicationStyle(page_height=500.0)).render_scores(
        [score], page_index_offset=3
    )

    assert len(pages) > 1
    assert 'class="annotation page-number"' in pages[0].svg
    assert ">4</text>" in pages[0].svg
    assert ">5</text>" in pages[1].svg


def test_custom_page_size_is_preserved() -> None:
    svg = render_jianpu_page_svg(
        "1=C\n4/4\n1 2 3 4 |",
        page_width=600,
        page_height=800,
    )
    root = _root(svg)

    assert root.attrib["width"] == "600"
    assert root.attrib["height"] == "800"


def test_measure_number_modes() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 | 2 | 3 | 4 | 5 | 6 |")

    all_svg = render_score_svg(score, RenderOptions(measure_number_mode="all"))
    none_svg = render_score_svg(
        score,
        RenderOptions(show_measure_numbers=False, measure_number_mode="none"),
    )
    row_svg = render_score_svg(score, RenderOptions(measure_number_mode="row_start"))

    assert all_svg.count('class="measure-no"') == 6
    assert 'class="measure-no"' not in none_svg
    assert 0 < row_svg.count('class="measure-no"') < 6


def test_service_writes_scene_render_map(tmp_path: Path) -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 |")
    score.measures[0].events[0].source_ids = ["s1:i10"]
    pages = PublicationRenderService().render_scores_a4_svg_pages(
        [score], tmp_path / "score.svg"
    )

    assert pages[0].path.exists()
    assert pages[0].render_map_path is not None
    payload = json.loads(pages[0].render_map_path.read_text(encoding="utf-8"))
    assert payload["anchors"][0]["selector"] == 'g[data-source-ids~="s1:i10"]'


def test_bundled_font_manifest_is_stable() -> None:
    registry = font_registry()

    assert len(registry.manifest_hash) == 64
    assert registry.measure("简谱 123", 20) > 0


def test_bundled_font_ink_bounds_are_deterministic() -> None:
    registry = font_registry()
    first = registry.ink_bounds("♯1●", 20)
    second = registry.ink_bounds("♯1●", 20)

    assert first == second
    assert first[0] < first[2]
    assert first[1] < first[3]


def test_ink_bounds_advances_cursor_for_multi_char_text() -> None:
    """ink_bounds must advance the cursor per character, so multi-char text
    width approximates advance (within side-bearing tolerance).  A regression
    where ``cursor_em`` only advanced on the error path made every multi-char
    bbox as narrow as the widest single glyph."""
    registry = font_registry()
    for text in ["Twinkle", "春天到了", "mf"]:
        ink = registry.ink_bounds(text, 18)
        advance = registry.measure(text, 18)
        ink_width = ink[2] - ink[0]
        assert abs(ink_width - advance) < 6.0, (
            f"{text!r}: ink_width={ink_width:.2f} vs advance={advance:.2f}"
        )


def test_a4_viewbox_is_stable() -> None:
    svg = render_scores_a4_pages([parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")])[0].svg
    root = _root(svg)

    assert root.attrib["width"] == "1240"
    assert root.attrib["height"] == "1754"
    assert root.attrib["viewBox"] == "0 0 1240 1754"


def _a4_svg_with_layout(
    score: JianpuScore,
    *,
    content_scale_percent: int = 100,
    system_gap_percent: int = 100,
    short_note_gap_percent: int = 100,
    beat_gap_percent: int = 100,
) -> tuple[ET.Element, object]:
    try:
        page = PublicationRenderService().build_scores_a4_svg_pages(
            [score],
            content_scale_percent=content_scale_percent,
            system_gap_percent=system_gap_percent,
            short_note_gap_percent=short_note_gap_percent,
            beat_gap_percent=beat_gap_percent,
        )[0]
    except TypeError as exc:
        pytest.fail(f"A4 renderer does not expose layout controls: {exc}")
    return _root(page.svg), page


def _physical_note_xs(root: ET.Element) -> list[float]:
    content = next(
        node for node in root if node.attrib.get("class") == "publication-content"
    )
    content_scale = _scale(content)
    return [
        _translate(node)[0] * content_scale
        for node in content.iter()
        if node.attrib.get("class") == "note"
    ]


def test_a4_content_scale_preserves_page_and_scales_render_metadata(
    tmp_path: Path,
) -> None:
    score = parse_jianpu_score("title=缩放测试\n1=C\n4/4\nq1 q2 q3 q4 |")
    score.measures[0].events[0].source_ids = ["s1:i10"]

    page = PublicationRenderService().render_scores_a4_svg_pages(
        [score],
        tmp_path / "scaled.svg",
        content_scale_percent=67,
        system_gap_percent=100,
        short_note_gap_percent=100,
    )[0]
    root = _root(page.path.read_text(encoding="utf-8"))

    assert root.attrib["width"] == "1240"
    assert root.attrib["height"] == "1754"
    assert root.attrib["viewBox"] == "0 0 1240 1754"
    assert (
        root.attrib["data-layout-key"]
        == "67:100:100:100:0:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    content = next(
        node for node in root if node.attrib.get("class") == "publication-content"
    )
    assert _scale(content) == pytest.approx(0.67)
    title = next(
        node for node in content.iter() if node.attrib.get("class") == "score-title"
    )
    assert float(title.attrib["data-font-size"]) == pytest.approx(33.5)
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
        page = PublicationRenderService().build_scores_a4_svg_pages(
            [score], short_note_gap_percent=percent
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
    page = PublicationRenderService().build_scores_a4_svg_pages(
        [score], short_note_gap_percent=20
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


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("content_scale_percent", 64),
        ("content_scale_percent", 101),
        ("system_gap_percent", 19),
        ("system_gap_percent", 181),
        ("margin_left_mm", -1),
        ("margin_left_mm", 51),
        ("header_gap_mm", 31),
        ("footer_protection_mm", -1),
        ("note_size_percent", 69),
        ("lyric_size_percent", 151),
        ("title_size_percent", 161),
        ("annotation_size_percent", 59),
        ("part_gap_percent", -1),
        ("voice_gap_percent", 201),
        ("lyric_line_gap_percent", 49),
        ("lyric_note_gap_percent", 201),
        ("short_note_gap_percent", 19),
        ("short_note_gap_percent", 181),
        ("beat_gap_percent", -1),
        ("beat_gap_percent", 201),
    ),
)
def test_a4_layout_options_reject_out_of_range_values(
    field: str,
    value: int,
) -> None:
    with pytest.raises(ValueError, match=field):
        A4LayoutOptions(**{field: value})


@pytest.mark.parametrize(
    "field",
    (
        "content_scale_percent",
        "system_gap_percent",
        "short_note_gap_percent",
        "beat_gap_percent",
    ),
)
def test_a4_layout_options_reject_non_integer_values(field: str) -> None:
    with pytest.raises(TypeError, match=field):
        A4LayoutOptions(**{field: "100"})


def test_expanded_mixed_short_notes_with_wide_ink_stay_inside_measure() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(1)],
            lyric="很宽的歌词",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(2, accidental=Fraction(-1))],
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 4),
            pitches=[JianpuPitch(3, accidental=Fraction(1))],
            start=Fraction(9, 4),
        ),
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(4)],
            lyric="另一段宽歌词",
            start=Fraction(5, 2),
        ),
        Event(
            kind="note",
            duration=Fraction(2),
            pitches=[JianpuPitch(5)],
            start=Fraction(9, 2),
        ),
    ]
    measure = Measure("1", duration=Fraction(13, 2), events=events)
    style = PublicationStyle(short_note_gap_scale=1.8)
    left, right = 20.0, 420.0

    positions = _event_positions(events, left, right, measure, style)

    for event, position in zip(events, positions, strict=True):
        box = measure_event_ink(event, style)
        assert position + box.left >= left - 1e-6
        assert position + box.right <= right + 1e-6


def test_system_gap_control_reduces_actual_distance_between_rows() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 |")
    score.measures[1].new_system = True

    standard, _ = _a4_svg_with_layout(score)
    compact, _ = _a4_svg_with_layout(score, system_gap_percent=20)

    def row_note_y(root: ET.Element) -> list[float]:
        content = next(
            node for node in root if node.attrib.get("class") == "publication-content"
        )
        scale = _scale(content)
        return sorted(
            {
                _translate(node)[1] * scale
                for node in content.iter()
                if node.attrib.get("class") == "note"
            }
        )

    standard_rows = row_note_y(standard)
    compact_rows = row_note_y(compact)
    assert len(standard_rows) == len(compact_rows) == 2
    assert compact_rows[1] - compact_rows[0] < standard_rows[1] - standard_rows[0]


def test_default_compact_layout_fits_more_music_on_each_a4_page() -> None:
    text = (
        "title=空间利用率\n1=C\n4/4\n"
        + " | ".join(["q1 q2 q3 q4 q5 q6 q7 q1" for _ in range(80)])
        + " |"
    )
    score = parse_jianpu_score(text)

    compact_pages = render_scores_a4_pages([score])
    standard_pages = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(
            content_scale_percent=100,
            system_gap_percent=100,
            short_note_gap_percent=100,
        ),
    )

    assert len(compact_pages) == 1
    assert len(standard_pages) == 2


def test_score_page_does_not_use_system_fonts() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    svg = render_score_page_svg(score, page_width=1240, page_height=1754)

    assert "font-family=" not in svg
    assert "<path" in svg


def test_staccato_uses_a_distinct_bounded_vector_triangle() -> None:
    root = _root(render_score_svg(staccato_score()))
    staccato_nodes = [
        node for node in root.iter() if "staccato" in node.attrib.get("class", "")
    ]

    assert staccato_nodes
    triangle = next(
        node
        for node in root.iter()
        if node.tag.endswith("path")
        and "performance-mark-primitive" in node.attrib.get("class", "")
        and node.attrib.get("fill") == "#171717"
    )
    assert triangle.attrib["d"].count("L") == 2


def test_high_octave_staccato_keeps_octave_dot_and_mark_distinct() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3, octave=1)],
        articulation="staccato",
        articulations=["staccato"],
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))

    octave_dot = next(
        node for node in root.iter() if node.attrib.get("class") == "octave-dot"
    )
    staccato = next(
        node
        for node in root.iter()
        if "performance-mark" in node.attrib.get("class", "").split()
        and "staccato" in node.attrib.get("class", "").split()
    )

    triangle = next(
        node
        for node in staccato.iter()
        if node.tag.endswith("path")
        and "performance-mark-primitive" in node.attrib.get("class", "")
    )
    assert "L" in triangle.attrib["d"]
    assert "cy" not in triangle.attrib
    assert float(octave_dot.attrib["cy"]) != float(staccato.attrib.get("cy", "nan"))


def test_system_height_grows_for_multiple_unpositioned_text_rows() -> None:
    plain = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
    )
    crowded = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
        text_blocks=[
            TextBlock("第一段", role="lyric"),
            TextBlock("第二段", role="lyric"),
            TextBlock("第三段", role="lyric"),
        ],
    )
    style = PublicationStyle()

    def height(measure: Measure) -> float:
        parts = [[JianpuScore(measures=[measure])]]
        return _break_systems(_build_cells(parts, style), style, 1)[0].height

    assert height(crowded) > height(plain)


def test_measure_text_layout_uses_text_start_for_horizontal_position() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        # 真实谱面的小节由事件铺满（休止符占位）；铺满后每个 start 都能
        # 归属到覆盖事件的实际 x 坐标。
        events=[
            Event(kind="note", duration=Fraction(1), pitches=[JianpuPitch(1)]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
            Event(kind="rest", duration=Fraction(1), pitches=[]),
        ],
        text_blocks=[
            TextBlock("左", role="expression", start=Fraction(0)),
            TextBlock("右", role="expression", start=Fraction(3)),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[measure])))
    texts = {
        node.attrib["aria-label"]: _translate(node)[0]
        for node in root.iter()
        if node.attrib.get("class") == "annotation"
        and node.attrib.get("aria-label") in {"左", "右"}
    }

    assert texts["左"] < texts["右"]


def test_legacy_and_timed_lyrics_share_baseline_below_note_attachments() -> None:
    legacy = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event(
                kind="note",
                duration=Fraction(1, 2),
                pitches=[JianpuPitch(3, octave=-1)],
                lyric="春",
            )
        ],
    )
    timed = Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event(
                kind="note",
                duration=Fraction(1, 2),
                pitches=[JianpuPitch(3, octave=-1)],
                lyrics={1: "春"},
            )
        ],
        text_blocks=[
            TextBlock(
                "春",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(1, 2),
                lyric_verse=1,
            )
        ],
    )
    style = PublicationStyle()

    legacy_layout = _measure_text_layout(legacy, 0.0, 150.0, 0.0, style)
    timed_layout = _measure_text_layout(timed, 0.0, 150.0, 0.0, style)

    assert [layout.text for layout in legacy_layout] == ["春"]
    assert [layout.text for layout in timed_layout] == ["春"]
    assert legacy_layout[0].bbox.y == timed_layout[0].bbox.y
    assert _measure_lyric_event_bottom(legacy, style) == _measure_lyric_event_bottom(
        timed, style
    )
    note_bottom = (
        style.event_baseline
        + measure_event_ink(
            replace(legacy.events[0], lyric=None, lyrics={}), style
        ).bottom
    )
    assert legacy_layout[0].bbox.y >= note_bottom + style.text_lyric_clearance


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


# ---------------------------------------------------------------------------
# Title resolution: jianpu text title= directive should win over default
# ---------------------------------------------------------------------------


def test_effective_title_resolution_order() -> None:
    from score_trans.exec.render.actions import _effective_title

    score = JianpuScore(title="My Song")

    # An explicit request title wins over everything else.
    assert _effective_title("Custom", [score]) == "Custom"

    # Without a request title the score title is used.
    assert _effective_title(None, [score]) == "My Song"

    # Neither present — there is no title, not a fallback string.
    assert _effective_title(None, [JianpuScore()]) is None
    assert _effective_title(None, []) is None


def test_score_carries_no_builtin_title() -> None:
    """The absence of a title must be representable, not simulated by a
    default string that later needs sentinel comparisons to undo."""
    from score_trans.domain.parse.notation_types import JianpuOptions
    from score_trans.services.render.options import RenderOptions

    assert JianpuScore().title is None
    assert JianpuOptions().title is None
    assert RenderOptions().title is None


def test_batch_render_returns_measure_boxes_with_page_local_source_ranges(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    pages = [
        BatchRenderPageRequest(
            jianpu_text="1=C\n4/4\n1 2 3 4 | 5 6 7 1 |",
            source_page_index=0,
        ),
        BatchRenderPageRequest(
            jianpu_text="1=C\n4/4\n1' 2' 3' 4' | 5 6 7 1 |",
            source_page_index=1,
        ),
    ]
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=pages, measure_number_mode="all")
    )

    boxes = [box for page in response.pages for box in page.measure_boxes]
    assert len(boxes) == 4
    for page in response.pages:
        path = uploads.get_path(page.svg_file_id)
        assert path is not None
        rendered = ET.parse(path).getroot()
        assert [
            node.attrib["data-measure-key"]
            for node in rendered.iter()
            if "data-measure-key" in node.attrib
        ] == [f"{box.part_index}:{box.index}" for box in page.measure_boxes]
    assert [box.source_page_index for box in boxes] == [0, 0, 1, 1]
    assert [box.measure_number for box in boxes] == [1, 2, 3, 4]
    expected = ["1 2 3 4 |", "5 6 7 1 |", "1' 2' 3' 4' |", "5 6 7 1 |"]
    for box, raw_expected in zip(boxes, expected, strict=True):
        assert box.source_start is not None and box.source_end is not None
        source = pages[box.source_page_index].jianpu_text or ""
        assert source[box.source_start : box.source_end] == raw_expected
        assert box.width > 0 and box.height > 0


def test_measure_preview_renders_only_the_draft_and_reports_syntax_errors(tmp_path):
    from score_trans.models.render.schemas import BatchMeasurePreviewRequest

    class IsolatedActions(RenderActions):
        def _build_batch_scores(self, req):
            raise AssertionError("A local draft cannot build batch scores")

    actions = IsolatedActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "measure-preview"))
    )
    local = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="1 3 3 4 |")
    )
    assert local.error is None
    assert local.svg is not None
    assert 'data-note-token="3"' in local.svg
    assert 'data-note-token="2"' not in local.svg
    extended = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="3/4\n1 2 3 | 4 5 6 |", beats=4)
    )
    assert extended.svg and 'data-measure-key="0:1"' in extended.svg
    invalid = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="1 ^bogus 3 |")
    )
    assert invalid.error and invalid.svg is None
    for marker in ("// @page 1", '// @part 1 name="Voice"'):
        with_marker = actions.render_batch_measure_preview(
            BatchMeasurePreviewRequest(draft=marker + chr(10) + "1 2 3 4 |")
        )
        assert with_marker.error and with_marker.svg is None


def test_measure_edit_index_reads_embedded_geometry_without_batch_source(tmp_path):
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )

    actions = RenderActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "measure-index"))
    )
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 |"
    result = actions.render_batch_a4(
        BatchRenderRequest(
            pages=[BatchRenderPageRequest(jianpu_text=text, source_page_index=2)]
        )
    )
    index = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=result.pages[0].svg_file_id)
    )
    assert not index.needs_source
    assert len(index.boxes) == 2
    first = index.boxes[0]
    assert first.source_page_index == 2 and first.width > 0 and first.height > 0
    assert first.source_start is not None and first.source_end is not None
    assert "1 2 3 4" in text[first.source_start : first.source_end]


def test_legacy_index_checks_part_relative_events_but_returns_page_body_offsets(
    tmp_path,
):
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "legacy-measure-index"))
    actions = RenderActions(uploads=uploads)
    text = """// @part 1 name="Voice"
1=C
4/4
1 2 3 4 |
// @part 2 name="Bass"
1=C
4/4
1 1 1 1 |"""
    request = BatchRenderRequest(pages=[BatchRenderPageRequest(jianpu_text=text)])
    rendered = actions.render_batch_a4(request)
    svg_path = uploads.get_path(rendered.pages[0].svg_file_id)
    assert svg_path is not None
    svg = _root(svg_path.read_text(encoding="utf-8"))
    svg.attrib.pop("data-measure-edit-boxes")
    legacy = tmp_path / "legacy.svg"
    legacy.write_bytes(ET.tostring(svg, encoding="utf-8"))
    svg_id = uploads.register(legacy)
    assert actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=svg_id)
    ).needs_source
    boxes = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=svg_id, batch=request)
    ).boxes
    bass = next(box for box in boxes if box.part_index == 1)
    assert "1 1 1 1" in text[bass.source_start : bass.source_end]


class _RecordingRenderActions(RenderActions):
    def __init__(self, uploads: UploadService) -> None:
        super().__init__(uploads=uploads)
        self.page_scores: list[list[JianpuScore]] = []

    def _build_batch_page_scores(self, req, page, **kwargs):
        scores = super()._build_batch_page_scores(req, page, **kwargs)
        self.page_scores.append(scores)
        return scores


def test_batch_render_inherits_page_state_when_header_is_omitted(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    pages = [
        BatchRenderPageRequest(
            jianpu_text="tempo=75\n1=G\n6/8\n1 2 3 |",
            source_page_index=0,
        ),
        BatchRenderPageRequest(
            jianpu_text="1 2 3 |\ntempo=90\n4/4\n1=C\n",
            source_page_index=1,
        ),
        BatchRenderPageRequest(jianpu_text="1 2 3 4 |", source_page_index=2),
    ]
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = _RecordingRenderActions(uploads)
    response = actions.render_batch_a4(
        BatchRenderRequest(pages=pages, measure_number_mode="all")
    )

    assert len(actions.page_scores) == 3
    first = actions.page_scores[0][0]
    second = actions.page_scores[1][0]
    third = actions.page_scores[2][0]
    assert (first.beats, first.beat_type, first.measures[0].tempo) == (6, 8, 75)
    # 第二页省略页眉时必须沿用上一页的 6/8 和 75 BPM，不能重新按 4/4/120 解析。
    assert (second.beats, second.beat_type) == (6, 8)
    assert (
        second.measures[0].beats_per_measure,
        second.measures[0].beat_type,
        second.measures[0].tempo,
    ) == (6, 8, 75)
    # 第 2 页末尾的声明作用于第 3 页，而不是被第 2 页最后的 Measure 覆盖。
    assert (third.target_key, third.beats, third.beat_type) == ("C", 4, 4)
    assert third.measures[0].tempo == 90
    assert response.pages


def test_batch_render_inherits_state_into_multipart_musicxml_pages(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    def page_xml(initial: bool) -> str:
        parts = []
        for part_id, step in [("P1", "G"), ("P2", "E")]:
            attributes = ""
            direction = ""
            if initial:
                attributes = (
                    "<attributes><divisions>2</divisions>"
                    "<key><fifths>1</fifths></key>"
                    "<time><beats>6</beats><beat-type>8</beat-type></time>"
                    "</attributes>"
                )
                if part_id == "P1":
                    direction = '<direction><sound tempo="75"/></direction>'
            parts.append(
                f'<part id="{part_id}"><measure number="1">{attributes}{direction}'
                f"<note><pitch><step>{step}</step><octave>4</octave></pitch>"
                "<duration>6</duration><type>half</type><dot/></note>"
                "</measure></part>"
            )
        return (
            '<score-partwise version="4.0"><part-list>'
            '<score-part id="P1"><part-name>A</part-name></score-part>'
            '<score-part id="P2"><part-name>B</part-name></score-part>'
            "</part-list>" + "".join(parts) + "</score-partwise>"
        )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    paths = []
    for name, initial in [("first.xml", True), ("second.xml", False)]:
        path = tmp_path / name
        path.write_text(page_xml(initial), encoding="utf-8")
        paths.append(path)
    file_ids = [uploads.register(path) for path in paths]
    actions = _RecordingRenderActions(uploads)

    response = actions.render_batch_a4(
        BatchRenderRequest(
            target_key="auto",
            pages=[
                BatchRenderPageRequest(
                    musicxml_file_id=file_id,
                    source_page_index=index,
                )
                for index, file_id in enumerate(file_ids)
            ],
        )
    )

    assert response.pages
    assert len(actions.page_scores) == 2
    for page_scores in actions.page_scores:
        assert [
            (
                score.target_key,
                score.beats,
                score.beat_type,
                score.measures[0].tempo,
            )
            for score in page_scores
        ] == [("G", 6, 8, 75), ("G", 6, 8, 75)]
    # The second page omits attributes entirely; divisions=2 must also survive.
    assert actions.page_scores[1][0].measures[0].events[0].duration == Fraction(3)


def test_batch_render_uses_jianpu_text_title_when_request_omits_one(
    tmp_path: Path,
) -> None:
    """When jianpu text has title=My Song and the request omits a title, the SVG
    renders 'My Song'. An explicit request title takes priority instead."""
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = RenderActions(uploads=uploads)
    req = BatchRenderRequest(
        pages=[
            BatchRenderPageRequest(
                jianpu_text="title=My Song\n1=C\n4/4\n1 2 3 4 |",
            )
        ],
        jianpu_content_scale_percent=75,
        jianpu_system_gap_percent=88,
        jianpu_short_note_gap_percent=85,
    )
    response = actions.render_batch_a4(req)

    svg_path = uploads.get_path(response.svg_file_id)
    assert svg_path is not None
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    assert (
        root.attrib["data-layout-key"]
        == "75:88:85:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    assert (
        response.pages[0].layout_key
        == "75:88:85:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    text_content = " ".join(node.text or "" for node in root.iter() if node.text)
    assert "My Song" in text_content

    req.title = "Custom"
    response = actions.render_batch_a4(req)
    svg_path = uploads.get_path(response.svg_file_id)
    assert svg_path is not None
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    text_content = " ".join(node.text or "" for node in root.iter() if node.text)
    assert "Custom" in text_content
    assert "My Song" not in text_content


@pytest.mark.parametrize(
    ("text_title", "page_title", "ocr_title", "expected"),
    [
        ("海阔天空", "简谱", None, "海阔天空"),
        (None, "海阔天空", "海阔天空", "海阔天空"),
        (None, "简谱", None, "简谱"),
    ],
)
def test_batch_title_is_native_and_does_not_duplicate_ocr_overlay(
    tmp_path: Path,
    text_title: str | None,
    page_title: str,
    ocr_title: str | None,
    expected: str,
) -> None:
    from score_trans.models.provenance.schemas import (
        SourceTextAttachment,
        TextPlacementAnchor,
    )
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    attachments = [
        SourceTextAttachment(
            id="composer",
            text="作曲者",
            role="other",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
        SourceTextAttachment(
            id="native-tempo",
            text="♩=84",
            role="expression",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
        SourceTextAttachment(
            id="different-tempo",
            text="♩=92",
            role="expression",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
    ]
    if ocr_title:
        attachments.append(
            SourceTextAttachment(
                id="title",
                text=ocr_title,
                role="title",
                anchor=TextPlacementAnchor(kind="score_start"),
            )
        )
    page = BatchRenderPageRequest(
        jianpu_text=(f"title={text_title}\n" if text_title else "")
        + "tempo=84\n1=G\n4/4\n1 2 3 4 |",
        title=page_title,
        text_attachments=attachments,
    )
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=[page], source_pages=[page.model_copy(deep=True)])
    )
    path = uploads.get_path(response.svg_file_id)
    assert path is not None
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    title = next(node for node in root.iter() if node.get("class") == "score-title")
    assert title.get("aria-label") == expected
    assert len([node for node in title if node.tag.endswith("path")]) == len(expected)
    assert [
        node.get("aria-label")
        for node in root.iter()
        if node.get("class") == "score-meta"
    ] == ["1=G    4/4    ♩=84"]
    assert [block.text for block in response.pages[0].text_blocks] == ["作曲者", "♩=92"]
    # Placement deduplication must not remove source OCR metadata from the request.
    assert page.text_attachments == attachments


def test_lyrics_align_with_quarter_note_positions() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(degree)],
            lyric=lyric,
            start=Fraction(index),
        )
        for index, (degree, lyric) in enumerate(
            [(1, "春"), (2, "眠"), (3, "觉"), (4, "晓")]
        )
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    assert [layout.text for layout in layouts] == ["春", "眠", "觉", "晓"]
    for layout, position in zip(layouts, positions, strict=True):
        center = layout.bbox.x + layout.bbox.width / 2
        assert abs(center - position) < 1.0


def test_edge_lyrics_align_with_eighth_notes_at_measure_edges() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(1)],
            lyric="春",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(2)],
            lyric="眠",
            start=Fraction(1, 2),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(3)],
            lyric="觉",
            start=Fraction(1),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(4)],
            lyric="晓",
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(5)],
            lyric="夜",
            start=Fraction(3),
        ),
        Event(
            kind="note",
            duration=Fraction(1, 2),
            pitches=[JianpuPitch(6)],
            lyric="雨",
            start=Fraction(7, 2),
        ),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    assert [layout.text for layout in layouts] == ["春", "眠", "觉", "晓", "夜", "雨"]
    first_center = layouts[0].bbox.x + layouts[0].bbox.width / 2
    last_center = layouts[-1].bbox.x + layouts[-1].bbox.width / 2
    assert abs(first_center - positions[0]) < 1.0
    assert abs(last_center - positions[-1]) < 1.0


def test_first_lyric_aligns_when_wide_lyric_pushes_first_note() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            lyric="春眠",
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(2)],
            lyric="觉",
            start=Fraction(1),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(3)],
            lyric="晓",
            start=Fraction(2),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(4)],
            lyric="鸟",
            start=Fraction(3),
        ),
    ]
    measure = Measure("1", duration=Fraction(4), events=events)
    style = PublicationStyle()
    x, width = 0.0, 440.0
    clip_left = x + style.barline_gutter
    clip_right = x + width - style.barline_gutter
    positions = _event_positions(events, clip_left, clip_right, measure, style)

    layouts = _measure_text_layout(measure, x, width, 0.0, style)

    # 中文歌词主体居中于被其宽度推动后的实际音符位置。
    first_center = layouts[0].bbox.x + layouts[0].bbox.width / 2
    assert abs(first_center - positions[0]) < 1.0
    assert first_center > clip_left

    # 端到端：渲染出的歌词节点 x 与首个音符节点 x 一致。
    root = _root(render_score_svg(JianpuScore(measures=[measure])))
    lyric_x = next(
        float(node.attrib["data-bbox"].split()[0])
        + float(node.attrib["data-bbox"].split()[2]) / 2
        for node in root.iter()
        if node.attrib.get("class") == "lyric"
        and node.attrib.get("aria-label") == "春眠"
    )
    note_xs = sorted(
        _translate(node)[0]
        for node in root.iter()
        if node.attrib.get("class") == "note"
    )
    assert note_xs
    assert abs(lyric_x - note_xs[0]) < 1.0


def test_measure_text_layout_falls_back_without_visual_events() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[],
        text_blocks=[TextBlock("词", role="lyric", start=Fraction(0))],
    )
    style = PublicationStyle()

    layouts = _measure_text_layout(measure, 0.0, 440.0, 0.0, style)

    assert [layout.text for layout in layouts] == ["词"]
    assert layouts[0].bbox.x >= style.barline_gutter
    assert layouts[0].bbox.x + layouts[0].bbox.width <= 440 - style.barline_gutter


def test_lyrics_are_centered_while_annotations_remain_centered() -> None:
    """普通歌词居中于音符，注解继续使用居中定位。"""
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            lyric="春",
            start=Fraction(index),
        )
        for index in range(2)
    ]
    measure = Measure(
        "1",
        duration=Fraction(2),
        events=events,
        text_blocks=[
            TextBlock("rit.", role="expression", start=Fraction(0)),
        ],
    )
    root = _root(render_score_svg(JianpuScore(measures=[measure])))

    lyric_nodes = [node for node in root.iter() if node.attrib.get("class") == "lyric"]
    annotation_nodes = [
        node
        for node in root.iter()
        if node.attrib.get("class") == "annotation"
        and node.attrib.get("aria-label") == "rit."
    ]
    note_nodes = [node for node in root.iter() if node.attrib.get("class") == "note"]
    assert lyric_nodes and annotation_nodes and note_nodes

    for lyric_node, note_node in zip(lyric_nodes, note_nodes, strict=True):
        lyric_box = [float(value) for value in lyric_node.attrib["data-bbox"].split()]
        lyric_x = lyric_box[0] + lyric_box[2] / 2
        note_x = _translate(note_node)[0]
        assert abs(lyric_x - note_x) < 1.0, (
            f"歌词 x={lyric_x:.1f} 应与音符 x={note_x:.1f} 对齐"
        )

    # 注解：transform 末段 translate(offset 0) 中 offset<0（居中偏移）。
    for ann_node in annotation_nodes:
        ann_x = _translate(ann_node)[0]
        # 注解的首个 translate x 也是音符 x，但末段 translate 有偏移
        assert ann_x > 0


def _assert_rendered_lyrics_align_with_notes(svg: str) -> None:
    """逐字断言：渲染结果中每个歌词与同一行声部中 x 最近的音符对齐（< 1px）。"""
    root = _root(svg)
    notes = [
        _translate(node) for node in root.iter() if node.attrib.get("class") == "note"
    ]
    content = next(
        node for node in root if node.attrib.get("class") == "publication-content"
    )
    content_scale = _scale(content)
    lyrics = [
        (
            (
                (
                    float(node.attrib["data-bbox"].split()[0])
                    + float(node.attrib["data-bbox"].split()[2]) / 2
                )
                / content_scale,
                _translate(node)[1],
            ),
            node.attrib.get("aria-label"),
        )
        for node in root.iter()
        if node.attrib.get("class") == "lyric"
    ]
    assert lyrics
    for (lyric_x, lyric_y), text in lyrics:
        above = [(nx, ny) for nx, ny in notes if ny < lyric_y - 5]
        assert above, f"歌词 {text} 下方找不到音符行"
        staff_y = max(ny for _, ny in above)
        row = [nx for nx, ny in above if abs(ny - staff_y) < 2]
        note_x = min(row, key=lambda value: abs(value - lyric_x))
        assert abs(lyric_x - note_x) < 1.0, (
            f"歌词 {text}: x={lyric_x:.1f}, 最近音符 x={note_x:.1f}"
        )


def test_lyrics_align_with_notes_in_multi_part_render() -> None:
    parts = parse_jianpu_parts(
        "1=C\n4/4\n"
        '// @part 1 name="a"\n'
        "1 2 3 4 | 5 6 7 1 |\n"
        '// @part 2 name="b"\n'
        "1 2 3 4 | 5 6 7 1 |\n"
        "/L: 春 眠 觉 晓 | 夜 来 风 雨/"
    )

    pages = render_scores_a4_pages([part.score for part in parts])

    _assert_rendered_lyrics_align_with_notes(pages[0].svg)


def test_lyrics_align_with_notes_in_mixed_duration_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\nh1 2 3 | w5 |\n/L: h春 眠 觉 | 夜/")

    pages = render_scores_a4_pages([score])

    _assert_rendered_lyrics_align_with_notes(pages[0].svg)


def test_measure_text_layout_interpolates_between_event_positions() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(2)],
            start=Fraction(2),
        ),
    ]
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=events,
        text_blocks=[
            TextBlock("中", role="expression", start=Fraction(1)),
            TextBlock("尾", role="expression", start=Fraction(3)),
        ],
    )
    style = PublicationStyle()
    event_spans = [(Fraction(0), Fraction(1), 100.0), (Fraction(2), Fraction(3), 300.0)]

    layouts = _measure_text_layout(
        measure, 0.0, 440.0, 0.0, style, event_spans=event_spans
    )

    by_text = {layout.text: layout for layout in layouts}
    middle = by_text["中"].bbox.x + by_text["中"].bbox.width / 2
    tail = by_text["尾"].bbox.x + by_text["尾"].bbox.width / 2
    # start=1 在 0/2 两事件中点 -> x=200；start=3 越过末事件 -> 钳制到 300
    assert abs(middle - 200.0) < 1.0
    assert abs(tail - 300.0) < 1.0


def test_ending_continuation_label_clears_previous_system_lyrics() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n{1,2.} 1 2 3 4 | 2 3 4 5 | 3 4 5 6 | {.} 4 5 6 7 |\n"
        "/L: 四 二 三 四 | 五 六 七 八 | 九 十 十 一 | 十 二 十 三 四/"
    )
    score.measures[1].new_system = True
    root = _root(
        render_score_svg(
            score,
            RenderOptions(
                title="",
                width=800,
                margin=24,
                show_measure_numbers=True,
                show_title=False,
                show_page_number=False,
            ),
        )
    )

    continuation = next(
        node
        for node in _ending_nodes(root, "annotation")
        if node.attrib.get("data-ending-resumed") == "1"
    )
    label_x, label_y, _label_width, _label_height = _bbox(continuation)
    previous_lyric_bottoms = []
    for lyric in _ending_nodes(root, "lyric"):
        _x, y, _width, height = _bbox(lyric)
        if y + height < label_y:
            previous_lyric_bottoms.append(y + height)
    assert previous_lyric_bottoms
    assert label_y - max(previous_lyric_bottoms) >= 6
    assert label_x >= 0
    for node in _ending_nodes(root, "ending-line") + _ending_nodes(root, "ending-hook"):
        assert len(node.attrib["data-bbox"].split()) == 4
        assert node.attrib["data-ending-number"] == "1,2"


def test_ending_layout_reserves_space_for_every_part() -> None:
    lead = parse_jianpu_score("1=C\n4/4\n|: 1 | {1.} 2 | 3 :| {2.} 4 |")
    bass = parse_jianpu_score("1=C\n4/4\n|: 5, | {1.} 6, | 7, :| {2.} 1 |")

    lead.part_count = 2
    bass.part_count = 2
    bass.part_index = 1
    pages = PublicationRenderer().render_scores(
        [lead, bass], fit_content_height=True, show_title=False
    )

    assert len(pages) == 1
    root = _root(pages[0].svg)
    assert len(_ending_nodes(root, "ending-line")) == 4
    assert len(_ending_nodes(root, "ending-hook")) == 8
    assert (
        len(
            [
                node
                for node in _ending_nodes(root, "annotation")
                if node.attrib.get("data-ending-number")
            ]
        )
        == 4
    )


def test_fixed_measures_per_system_keeps_full_rows_and_natural_short_row() -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + "\n".join(["q1 q2 q3 q4 |"] * 10))

    page = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(measures_per_system=4)
    )[0]
    root = _root(page.svg)
    rows: dict[float, list[float]] = {}
    for node in root.iter():
        if node.attrib.get("class") != "measure":
            continue
        y = float(node.attrib["y1"])
        rows.setdefault(y, []).append(float(node.attrib["x1"]))

    ordered = [rows[y] for y in sorted(rows)]
    assert len(ordered) == 3
    assert ordered[1] == pytest.approx(ordered[0])
    assert len(ordered[2]) == 1
    assert ordered[2][0] == pytest.approx(ordered[0][0])


def test_fixed_five_fits_feasible_rows_even_when_the_shared_columns_do_not() -> None:
    style = PublicationStyle(measures_per_system=5)
    fractions = [0.38, 0.14, 0.14, 0.14, 0.14, 0.14, 0.38, 0.14, 0.14, 0.14, 0.14]
    cells = [
        _Cell(index, [], fraction * style.content_width, forced_page=index == 10)
        for index, fraction in enumerate(fractions)
    ]

    rows = _fixed_system_plan(cells, style, 5)

    assert [end for end, _ in rows] == [5, 10, 11]
    assert rows[-1][1] == pytest.approx([style.content_width / 5])
    for start, (end, widths) in zip((0, 5), rows[:2], strict=True):
        assert sum(widths) == pytest.approx(style.content_width)
        assert all(
            width >= cell.width
            for cell, width in zip(cells[start:end], widths, strict=True)
        )


def test_a4_layout_options_validate_measures_per_system() -> None:
    for value in (0, 3, 4, 5, 6, 7, 8):
        assert A4LayoutOptions(measures_per_system=value).measures_per_system == value
    for value in (1, 2, 9, "4", True):
        with pytest.raises(ValueError):
            A4LayoutOptions(measures_per_system=value)


def test_gap_lyrics_participate_in_horizontal_width_and_never_overflow() -> None:
    text = (
        "1=C\n4/4\n"
        + "\n".join(["0 0 0 0 |"] * 12)
        + "\n/L: "
        + " | ".join(
            ["averylonglyric averylonglyric averylonglyric averylonglyric"] * 12
        )
        + "/"
    )
    score = parse_jianpu_score(text)
    assert (
        sum(bool(event.lyric) for measure in score.measures for event in measure.events)
        == 0
    )
    assert sum(len(measure.text_blocks) for measure in score.measures) == 48

    pages = PublicationRenderer().render_scores([score])

    assert not any(
        issue["kind"] in {"page-overflow", "measure-overflow"}
        for page in pages
        for issue in page.scene.geometry_issues
    )


def test_gap_lyrics_expand_dense_measures_instead_of_failing() -> None:
    text = (
        "1=C\n4/4\n"
        + "\n".join(["0 0 0 0 |"] * 4)
        + "\n/L: "
        + " | ".join(
            ["averylonglyric averylonglyric averylonglyric averylonglyric"] * 4
        )
        + "/"
    )
    score = parse_jianpu_score(text)

    pages = PublicationRenderer(PublicationStyle(measures_per_system=4)).render_scores(
        [score]
    )

    assert len(pages) == 1
    assert not any(
        issue["kind"] in {"page-overflow", "measure-overflow"}
        for page in pages
        for issue in page.scene.geometry_issues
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


def _vertical_pitch_score() -> JianpuScore:
    return JianpuScore(
        title="行距复核",
        measures=[
            Measure(
                "1",
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(1)],
                    )
                ],
            ),
            Measure(
                "2",
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1, 4),
                        pitches=[JianpuPitch(1, octave=-1)],
                        lyric="很长的歌词内容",
                    )
                ],
                new_system=True,
            ),
            Measure(
                "3",
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(1, octave=1)],
                        articulations=["staccato"],
                    )
                ],
                new_system=True,
            ),
            Measure(
                "4",
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(1)],
                    )
                ],
                new_system=True,
            ),
        ],
    )


def _primary_note_baselines(page: PublicationPage, part_index: int = 0) -> list[float]:
    baselines: list[float] = []
    stack: list[tuple[SceneNode, str | int | None]] = [
        (node, None) for node in reversed(page.scene.nodes)
    ]
    while stack:
        node, inherited_part = stack.pop()
        current_part = node.attrs.get("data-part-index", inherited_part)
        if node.attrs.get("class") == "note" and str(current_part or 0) == str(
            part_index
        ):
            baselines.append(float(node.attrs["y"]))
        stack.extend((child, current_part) for child in reversed(node.children))
    return baselines


def _baseline_deltas(values: list[float]) -> list[float]:
    return [right - left for left, right in zip(values, values[1:], strict=False)]


@pytest.mark.parametrize("count", [4, 6])
@pytest.mark.parametrize("balanced", [False, True])
@pytest.mark.parametrize(
    ("setting", "low", "text"),
    [
        ("system_gap_percent", 40, "1=C\n4/4\n" + "1 2 3 4 |\n" * 40),
        (
            "part_gap_percent",
            75,
            '// @part 1 name="Piano"\n1=C\n4/4\n1 2 3 4 |\n'
            '// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |',
        ),
        ("voice_gap_percent", 80, "1=C\n4/4\n1 2 3 4 & 5 6 7 1 |"),
    ],
)
def test_fixed_layout_gap_adjustments_move_actual_svg_baselines(
    count: int, setting: str, low: int, text: str, balanced: bool
) -> None:
    def gap(value: int) -> float:
        layout = A4LayoutOptions(
            measures_per_system=count, balance_systems=balanced, **{setting: value}
        )
        page = render_scores_a4_pages(
            [part.score for part in parse_jianpu_parts(text)], layout=layout
        )[0]
        rows = sorted(
            {
                _translate(node)[1]
                for node in _root(page.svg).iter()
                if node.get("class") == "note"
            }
        )
        return (rows[1] - rows[0]) * layout.content_scale

    delta = gap(low + 25) - gap(low)
    if balanced and setting == "system_gap_percent":
        assert delta >= A4_UNITS_PER_MM * 0.25 - 0.004
    else:
        assert delta == pytest.approx(A4_UNITS_PER_MM, abs=0.004)


@pytest.mark.parametrize("count", [0, 4])
@pytest.mark.parametrize("scale", [65, 100])
@pytest.mark.parametrize(
    ("setting", "body", "upper", "lower"),
    [
        ("system_gap_px", "1 2 3 4 |\n" * 16, "note", "next-note-row"),
        (
            "part_gap_px",
            '1 2 3 4 |\n// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |',
            "note",
            "next-note-row",
        ),
        ("voice_gap_px", "1 2 3 4 & 5 6 7 1 |", "note", "next-note-row"),
        (
            "lyric_line_gap_px",
            "1 2 3 4 |\n/L: q春 q风 q细 q雨 & q明 q月 q清 q风/",
            "lyric",
            "second-verse",
        ),
        ("lyric_note_gap_px", "1 2 3 4 |\n/L: q春 q风 q细 q雨/", "note", "lyric"),
    ],
)
def test_exact_pixel_gaps_move_svg_ink_by_the_same_distance(
    count: int, scale: int, setting: str, body: str, upper: str, lower: str
) -> None:
    source = "1=C\n4/4\n" + body
    if setting == "part_gap_px":
        source = '// @part 1 name="Piano"\n' + source
    scores = [part.score for part in parse_jianpu_parts(source)]

    def distance(value: int) -> float:
        options = A4LayoutOptions(
            content_scale_percent=scale,
            measures_per_system=count,
            balance_systems=False,
            **{setting: value},
        )
        root = _root(render_scores_a4_pages(scores, layout=options)[0].svg)
        notes = sorted(
            {_translate(node)[1] for node in root.iter() if node.get("class") == "note"}
        )
        lyrics = {
            node.get("aria-label"): _translate(node)[1]
            for node in root.iter()
            if node.get("class") == "lyric"
        }
        rows = {"note": notes[0]}
        if lower == "next-note-row":
            rows[lower] = notes[1]
        else:
            rows["lyric"] = lyrics["春"]
            if lower == "second-verse":
                rows[lower] = lyrics["明"]
        return (rows[lower] - rows[upper]) * options.content_scale

    delta_px = (distance(4) - distance(0)) * CSS_PX_PER_MM / A4_UNITS_PER_MM
    assert delta_px == pytest.approx(4, abs=0.05)


@pytest.mark.parametrize("measures_per_system", [0, 4])
def test_minimum_system_gap_stays_compact_with_page_balancing(
    measures_per_system: int,
) -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + "1 2 3 4 | " * 24)

    def baselines(balance: bool) -> list[float]:
        pages = render_scores_a4_pages(
            [score],
            layout=A4LayoutOptions(
                measures_per_system=measures_per_system,
                system_gap_px=0,
                balance_systems=balance,
            ),
        )
        return sorted(
            {
                _translate(node)[1]
                for node in _root(pages[0].svg).iter()
                if node.get("class") == "note"
            }
        )

    balanced = baselines(True)
    assert len(balanced) >= 3
    assert balanced == baselines(False)
    assert max(right - left for left, right in pairwise(balanced)) <= 100


@pytest.mark.parametrize("measures_per_system", [0, 4])
def test_zero_piano_part_gap_packs_the_two_staves_around_their_ink(
    measures_per_system: int,
) -> None:
    parts = parse_jianpu_parts(
        '// @part 1 name="Piano"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1 |'
    )
    page = render_scores_a4_pages(
        [part.score for part in parts],
        layout=A4LayoutOptions(
            measures_per_system=measures_per_system,
            part_gap_px=0,
            system_gap_px=0,
        ),
    )[0]
    rows = sorted(
        {
            _translate(node)[1]
            for node in _root(page.svg).iter()
            if node.get("class") == "note"
        }
    )
    assert len(rows) == 2
    assert 25 < rows[1] - rows[0] < 60


@pytest.mark.parametrize(
    ("setting", "values"),
    [
        ("short_note_gap_percent", [20, 40, 100, 180]),
        ("beat_gap_percent", [0, 50, 100, 150, 200]),
    ],
)
def test_fixed_layout_rhythm_controls_use_their_range_on_mixed_subdivisions(
    setting: str, values: list[int]
) -> None:
    def drawing(content: str, value: int) -> str:
        score = parse_jianpu_score("1=C\n4/4\n" + content * 8)
        options = A4LayoutOptions(measures_per_system=4, **{setting: value})
        page = render_scores_a4_pages([score], layout=options)[0]
        return _root(page.svg).attrib["data-layout-drawing"]

    assert len({drawing("q1 q2 3 q4 q5 6 |\n", value) for value in values}) == len(
        values
    )
    expected = len(values) if setting == "beat_gap_percent" else 1
    assert (
        len({drawing("q1 q2 q3 q4 q5 q6 q7 q1' |\n", value) for value in values})
        == expected
    )


def test_sparse_fixed_page_reports_footer_guides_without_changing_the_drawing() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    roots = [
        _root(
            render_scores_a4_pages(
                [score],
                layout=A4LayoutOptions(
                    measures_per_system=4, footer_protection_mm=value
                ),
            )[0].svg
        )
        for value in (2, 20)
    ]
    assert roots[0].get("data-layout-drawing") == roots[1].get("data-layout-drawing")
    assert roots[0].get("data-layout-margin-y") == roots[1].get("data-layout-margin-y")
    assert float(roots[0].attrib["data-layout-footer-y"]) > float(
        roots[1].attrib["data-layout-footer-y"]
    )
    assert "systems" not in roots[0].attrib["data-layout-features"].split()


@pytest.mark.parametrize("header_gap_mm", [0, 8.5])
def test_a4_header_gap_uses_each_rendered_pages_header_height(
    header_gap_mm: float,
) -> None:
    title = "很长的谱面标题" * 16
    score = parse_jianpu_score(f"title={title}\n1=C\n4/4\n" + "1 2 3 4 |\n" * 72)
    pages = render_scores_a4_pages(
        [score],
        layout=A4LayoutOptions(measures_per_system=4, header_gap_mm=header_gap_mm),
    )
    assert len(pages) > 1
    roots = [_root(page.svg) for page in pages]
    bounds = [
        (
            float(root.attrib["data-layout-header-bottom-y"]),
            float(root.attrib["data-layout-first-system-top-y"]),
        )
        for root in roots
    ]
    assert bounds[0][0] > bounds[1][0]
    for top, bottom in bounds:
        assert bottom - top == pytest.approx(header_gap_mm * A4_UNITS_PER_MM, abs=0.002)


@pytest.mark.parametrize("fit_content_height", [False, True])
def test_fixed_mode_primary_baselines_use_pairwise_safe_distances(
    fit_content_height: bool,
) -> None:
    style = PublicationStyle(measures_per_system=4)
    pages = PublicationRenderer(style).render_scores(
        [_vertical_pitch_score()], fit_content_height=fit_content_height
    )

    assert len(pages) == 1
    deltas = _baseline_deltas(_primary_note_baselines(pages[0]))
    assert len(deltas) == 3
    assert all(delta >= style.note_size * 1.8 - 1e-6 for delta in deltas)
    assert max(deltas) > min(deltas)
    assert not pages[0].scene.geometry_issues


def test_fixed_mode_height_packing_keeps_every_note_and_respects_page_bounds() -> None:
    score = _vertical_pitch_score()
    for height in (600, 650):
        pages = PublicationRenderer(
            PublicationStyle(page_height=height, measures_per_system=4)
        ).render_scores([score])
        assert len(pages) == 2
        assert sum(len(_primary_note_baselines(page)) for page in pages) == 4
        for page in pages:
            values = _primary_note_baselines(page)
            assert values == sorted(values)
            assert not any(
                issue["kind"] == "page-overflow" for issue in page.scene.geometry_issues
            )


@pytest.mark.parametrize("count", [0, 4])
@pytest.mark.parametrize("balanced", [False, True])
@pytest.mark.parametrize("manual_break", [False, True])
def test_minimum_page_count_fills_earliest_page(
    count: int, balanced: bool, manual_break: bool
) -> None:
    score = _vertical_pitch_score()
    score.measures[2].new_page = manual_break
    pages = PublicationRenderer(
        PublicationStyle(
            page_height=650, measures_per_system=count, balance_systems=balanced
        )
    ).render_scores([score])

    assert [len(_primary_note_baselines(page)) for page in pages] == (
        [2, 2] if manual_break else [3, 1]
    )
    assert not any(
        issue["kind"] == "page-overflow"
        for page in pages
        for issue in page.scene.geometry_issues
    )


def test_fixed_mode_multi_part_reference_baselines_share_document_pitch() -> None:
    melody = _vertical_pitch_score()
    melody.part_index, melody.part_count, melody.part_name = 0, 2, "Voice"
    accompaniment = JianpuScore(
        part_index=1,
        part_count=2,
        part_name="Piano",
        measures=[
            Measure(
                str(index + 1),
                duration=Fraction(1),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        pitches=[JianpuPitch(5)],
                    )
                ],
                new_system=index > 0,
            )
            for index in range(4)
        ],
    )

    page = PublicationRenderer(PublicationStyle(measures_per_system=4)).render_scores(
        [melody, accompaniment]
    )[0]

    deltas = _baseline_deltas(_primary_note_baselines(page, part_index=0))
    assert len(deltas) == 3
    assert all(delta > 0 for delta in deltas)
    assert max(deltas) > min(deltas)


def test_a4_page_geometry_controls_use_physical_millimetres() -> None:
    score = parse_jianpu_score("title=Page Geometry\n1=C\n4/4\n1 2 3 4 |")
    units_per_mm = 1240 / 210
    layout = A4LayoutOptions(
        content_scale_percent=100,
        margin_top_mm=20,
        margin_bottom_mm=10,
        margin_left_mm=15,
        margin_right_mm=20,
        header_gap_mm=8,
        footer_protection_mm=3,
    )

    page = PublicationRenderService().build_scores_a4_svg_pages([score], layout=layout)[
        0
    ]
    root = _root(page.svg)
    terminal_lines = [
        node
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]
    title = next(
        node for node in root.iter() if node.attrib.get("class") == "score-title"
    )

    assert max(float(node.attrib["x1"]) for node in terminal_lines) > 15 * units_per_mm
    assert _translate(title)[1] == pytest.approx(20 * units_per_mm + 26, abs=0.001)

    low_header = PublicationRenderService().build_scores_a4_svg_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=100, header_gap_mm=2)
    )[0]
    high_header = PublicationRenderService().build_scores_a4_svg_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=100, header_gap_mm=10)
    )[0]

    def first_note_y(page) -> float:
        return _translate(
            next(
                node
                for node in _root(page.svg).iter()
                if node.attrib.get("class") == "note"
            )
        )[1]

    assert first_note_y(high_header) - first_note_y(low_header) == pytest.approx(
        8 * units_per_mm, abs=0.001
    )


def test_a4_typography_controls_scale_independent_text_roles() -> None:
    score = parse_jianpu_score(
        "title=Typography\n1=C\n4/4\n1 2 3 4 |",
    )
    score.measures[0].events[0].lyric = "word"
    score.measures[0].events[0].dynamic = "mf"
    layout = A4LayoutOptions(
        content_scale_percent=100,
        note_size_percent=120,
        lyric_size_percent=80,
        title_size_percent=130,
        annotation_size_percent=110,
    )

    page = PublicationRenderService().build_scores_a4_svg_pages([score], layout=layout)[
        0
    ]
    root = _root(page.svg)

    def font_size(class_name: str) -> float:
        node = next(
            node
            for node in root.iter()
            if class_name in node.attrib.get("class", "").split()
        )
        return float(node.attrib["data-font-size"])

    assert font_size("note") == pytest.approx(PublicationStyle().note_size * 1.2)
    assert (
        next(node for node in root.iter() if node.attrib.get("class") == "note").get(
            "data-font-weight"
        )
        == "700"
    )
    assert font_size("lyric") == pytest.approx(14.4)
    assert font_size("score-title") == pytest.approx(65)
    assert font_size("dynamic") == pytest.approx(16.5 * 1.8)
    assert font_size("measure-no") == pytest.approx(16.5)

    default_title = PublicationRenderService().build_scores_a4_svg_pages(
        [score], layout=A4LayoutOptions(content_scale_percent=100)
    )[0]
    smaller_title = PublicationRenderService().build_scores_a4_svg_pages(
        [score],
        layout=A4LayoutOptions(content_scale_percent=100, title_size_percent=60),
    )[0]
    larger_title = PublicationRenderService().build_scores_a4_svg_pages(
        [score],
        layout=A4LayoutOptions(content_scale_percent=100, title_size_percent=160),
    )[0]

    def first_note_y(page) -> float:
        return _translate(
            next(
                node
                for node in _root(page.svg).iter()
                if node.attrib.get("class") == "note"
            )
        )[1]

    assert first_note_y(larger_title) > first_note_y(page)
    assert first_note_y(default_title) == pytest.approx(first_note_y(smaller_title))


def test_lyric_note_and_lyric_line_gaps_are_independent() -> None:
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[Event(kind="note", duration=Fraction(4), pitches=[JianpuPitch(1)])],
        text_blocks=[
            TextBlock(
                "first",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(4),
                lyric_verse=1,
            ),
            TextBlock(
                "second",
                role="lyric",
                start=Fraction(0),
                duration=Fraction(4),
                lyric_verse=2,
            ),
        ],
    )
    style = PublicationStyle()
    default = _measure_text_layout(measure, 0, 300, 0, style)
    note_gap = _measure_text_layout(
        measure,
        0,
        300,
        0,
        replace(
            style,
            text_lane_clearance=style.text_lane_clearance * 1.5,
            text_lyric_clearance=style.text_lyric_clearance * 1.5,
        ),
    )
    line_gap = _measure_text_layout(
        measure,
        0,
        300,
        0,
        replace(style, text_lane_gap=style.text_lane_gap * 1.5),
    )

    assert note_gap[0].bbox.y > default[0].bbox.y
    assert note_gap[1].bbox.y - note_gap[0].bbox.y == pytest.approx(
        default[1].bbox.y - default[0].bbox.y
    )
    assert line_gap[0].bbox.y == pytest.approx(default[0].bbox.y)
    assert line_gap[1].bbox.y - line_gap[0].bbox.y > (
        default[1].bbox.y - default[0].bbox.y
    )
