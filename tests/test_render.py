from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.render.layout import (
    PUBLICATION_ENGINE_VERSION,
)
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
)
from score_trans.services.render import (
    RenderOptions,
)
from score_trans.services.render.engraving.mark_layout import mark_layouts  # noqa: E402
from score_trans.services.render.engraving.pitch_layout import (
    pitch_layouts,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
    render_scores_a4_pages,
)
from score_trans.services.render.source_ranges import _renumber_scores_continuously

from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _text_box,
)


def _text_bbox(node: ET.Element) -> tuple[float, float, float, float]:
    left, top, right, bottom = _text_box(node)
    return left, top, right - left, bottom - top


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


@pytest.mark.parametrize(
    ("meter", "ticks"),
    [("3/4", 1440), ("4/4", 1920), ("6/4", 2880), ("3/8", 720), ("6/8", 1440)],
)
def test_w0_render_uses_current_meter_capacity(meter: str, ticks: int) -> None:
    root = _root(render_jianpu_svg(f"1=C\n{meter}\nw0 |"))
    assert int(root.attrib["data-playback-end-tick"]) == ticks
    zeros = [n for n in root.iter() if n.get("class") == "note"]
    assert [n.get("aria-label") for n in zeros] == ["0"] * int(meter.split("/")[0])
    assert not any(
        n.get("class") in {"multi-rest-count", "multi-rest-bar", "extension-line"}
        for n in root.iter()
    )
    assert any(
        "duration-line" in n.get("class", "") for n in root.iter()
    ) == meter.endswith("/8")
    anchors = [n for n in root.iter() if n.get("data-note-token") == "w0"]
    assert len(anchors) == 1
    assert anchors[0].get("data-source-start-utf16") == "8"
    assert any(n.get("aria-label") == "0" for n in anchors[0].iter())


def test_long_rests_render_as_repeated_zeros_without_extension_lines() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n0 0 0 0 | h0 3 4 |"))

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
    assert mark_box[0] + mark_box[2] < float(extension.attrib["x1"])
    assert mark_box[0] >= note_box[0] + note_box[2]
    note_bottom = note_box[1] + note_box[3]
    mark_center = mark_box[1] + mark_box[3] / 2
    assert mark_center == pytest.approx(
        note_box[1] + note_box[3] / 2 + style.note_size * 0.14, abs=0.01
    )
    assert note_box[1] < mark_center < note_bottom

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
    assert mark_box[1] + mark_box[3] / 2 == pytest.approx(
        note_bottom - note_box[3] / 2 + style.note_size * 0.14, abs=0.01
    )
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
        expected = (
            row.note_box.top + row.note_box.bottom
        ) / 2 + style.note_size * style.chord_scale_y * 0.14
        assert (mark.ink_box.top + mark.ink_box.bottom) / 2 == pytest.approx(expected)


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
