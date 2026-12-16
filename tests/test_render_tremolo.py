"""轮指随每个数字定位，附点与减时线保持独立。"""

from __future__ import annotations

import re
from fractions import Fraction

import pytest
from score_trans.models.score import Event, JianpuPitch
from score_trans.services.render.engraving.mark_graphics import build_mark_graphic
from score_trans.services.render.engraving.mark_layout import mark_layouts
from score_trans.services.render.engraving.pitch_layout import (
    duration_dot_boxes,
    pitch_layouts,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_jianpu_svg

from tests.fixtures.render_helpers import _bbox, _root


@pytest.mark.parametrize("size", [20, 32, 42])
def test_slash_geometry_matches_note_size(size: int) -> None:
    style = PublicationStyle(note_size=size)
    mark = build_mark_graphic("tremolo", 0, 0, style, role="ornament", source_attrs={})
    path = mark.children[0].attrs
    assert path["stroke-width"] == pytest.approx(max(1, size * 0.06))
    values = list(map(float, re.findall(r"-?\d+(?:\.\d+)?", str(path["d"]))))
    assert len(values) == 12
    for i in range(3):
        x, y, end_x, end_y = values[i * 4 : i * 4 + 4]
        assert x == pytest.approx(values[0])
        assert end_x - x == pytest.approx(size * 0.34)
        assert y - end_y == pytest.approx(size * 0.18)
        assert y - values[1] == pytest.approx(i * size * 0.12)


@pytest.mark.parametrize("chord", [False, True])
@pytest.mark.parametrize(
    "duration,dots",
    [
        (1, 0),
        (Fraction(1, 2), 0),
        (Fraction(1, 4), 0),
        (Fraction(3, 4), 1),
        (Fraction(7, 8), 2),
    ],
)
def test_tremolo_tracks_digits_not_octave_dots(
    chord: bool, duration: Fraction | int, dots: int
) -> None:
    style = PublicationStyle()
    pitches = [JianpuPitch(1, -2)]
    if chord:
        pitches.extend([JianpuPitch(3, -1), JianpuPitch(5, 1)])
    event = Event(
        kind="note",
        duration=Fraction(duration),
        dotted=dots,
        pitches=pitches,
        ornaments=["tremolo"],
    )
    rows = pitch_layouts(event, style)
    marks = mark_layouts(event, style)
    assert len(marks) == len(pitches)
    assert len({m.ink_box.left for m in marks}) == 1
    size = style.note_size * (style.chord_scale_y if chord else 1)
    for row, mark in zip(rows, marks, strict=True):
        box = mark.ink_box
        center = (row.note_box.top + row.note_box.bottom) / 2
        assert (box.top + box.bottom) / 2 == pytest.approx(center + 0.14 * size)
        assert box.left > row.note_box.right
        assert all(box.left > dot.right for dot in duration_dot_boxes(event, style))
        assert box.width == pytest.approx(0.34 * size + max(1, 0.06 * size))


def test_whole_bar_tremolo_preserves_note_and_chord_count() -> None:
    root = _root(render_jianpu_svg("instrument=ruan\n4/4\n(^l) 1 [1+3+5] h2 |"))
    marks = [_bbox(n) for n in root.iter() if n.get("aria-label") == "tremolo"]
    assert len(marks) == 5
    dash = next(n for n in root.iter() if n.get("class") == "extension-line")
    assert max(x + w for x, _, w, _ in marks) < float(dash.get("x1"))


def test_tremolo_treated_as_ink_before_tuplet_extension() -> None:
    root = _root(
        render_jianpu_svg(
            "instrument=ruan\n4/4\nh$^l[6,+4,] ^l h[6,+4,]~$ "
            + r"\mf ^. ^l ~q4, ^l q5, |"
        )
    )
    chord = next(n for n in root.iter() if n.get("data-note-token") == "h[6,+4,]~")
    marks = [_bbox(n) for n in chord.iter() if n.get("aria-label") == "tremolo"]
    dash = next(n for n in chord.iter() if n.get("class") == "extension-line")
    assert len(marks) == 2
    assert max(x + w for x, _, w, _ in marks) + 2 < float(dash.attrib["x1"])


@pytest.mark.parametrize("slide", ["^ds", "^dx", "^dh"])
def test_slide_clears_tremolo(slide: str) -> None:
    root = _root(render_jianpu_svg(f"instrument=erhu\n4/4\n^l {slide} 1 2 3 4 |"))
    marks = [n for n in root.iter() if "performance-mark" in n.get("class", "").split()]
    tremolo, other = sorted(marks, key=lambda n: n.get("data-mark") != "tremolo")
    x, _, width, _ = _bbox(tremolo)
    assert x + width < _bbox(other)[0]


def test_each_chord_row_retains_both_dot_sources() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_score
    from score_trans.domain.sources.provenance import apply_text_anchors
    from score_trans.models.provenance.schemas import TextAnchor
    from score_trans.services.render.main import render_score_svg

    text = "^l [1+3+5].. s2 3 4 |"
    score = parse_jianpu_score(text)
    start = text.index(".")
    apply_text_anchors(
        score,
        [
            TextAnchor(
                source_id=f"s1:i{i}",
                role="augmentation_dot",
                start_utf16=start + i,
                end_utf16=start + i + 1,
            )
            for i in (0, 1)
        ],
    )
    root = _root(render_score_svg(score))
    assert [
        n.get("data-source-ids") for n in root.iter() if n.get("class") == "rhythm-dot"
    ] == ["s1:i0", "s1:i1"] * 3
