from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest
from score_trans.models.score import Event, JianpuPitch, Measure, TextBlock
from score_trans.services.render.engraving.fonts import font_registry
from score_trans.services.render.engraving.cells import _lyric_lanes
from score_trans.services.render.engraving.layout_types import _Anchor
from score_trans.services.render.engraving.measure_text import _measure_text_layout
from score_trans.services.render.engraving.scene import BBox, PublicationScene
from score_trans.services.render.engraving.spanners import _spanner
from score_trans.services.render.engraving.style import (
    PublicationStyle,
)
from score_trans.services.render.engraving.svg_backend import scene_to_svg


def _measure(lyric: str = "") -> Measure:
    return Measure(
        "1",
        duration=Fraction(4),
        events=[
            Event(
                "note",
                Fraction(1),
                [JianpuPitch(index + 1)],
                start=Fraction(index),
                lyric=lyric if index == 0 else None,
            )
            for index in range(4)
        ],
    )


def test_east_asian_lyrics_are_centered_and_punctuation_hangs() -> None:
    style = PublicationStyle()
    plain = _measure("春")
    punctuated = _measure("春，")
    spans = [
        (event.start, event.start + event.duration, 100 + index * 80)
        for index, event in enumerate(plain.events)
    ]
    plain_layout = _measure_text_layout(plain, 0, 500, 0, style, event_spans=spans)[0]
    punctuated_layout = _measure_text_layout(
        punctuated, 0, 500, 0, style, event_spans=spans
    )[0]
    assert plain_layout.bbox.x + plain_layout.bbox.width / 2 == pytest.approx(
        100, abs=0.3
    )
    # The comma hangs right; it is not counted as part of the centered Han character.
    assert punctuated_layout.bbox.x + punctuated_layout.bbox.width / 2 > 100


def test_melisma_remains_left_aligned_to_its_starting_note() -> None:
    measure = _measure()
    measure.text_blocks = [
        TextBlock("春", role="lyric", start=Fraction(0), duration=Fraction(1)),
        TextBlock("晓", role="lyric", start=Fraction(2), duration=Fraction(1)),
    ]
    spans = [
        (event.start, event.start + event.duration, 100 + index * 80)
        for index, event in enumerate(measure.events)
    ]
    layout = _measure_text_layout(
        measure, 0, 500, 0, PublicationStyle(), event_spans=spans
    )[0]
    size = layout.font_size
    ink_left = font_registry().ink_bounds("春", size, 500)[0]
    assert layout.bbox.x - ink_left == pytest.approx(100)


def test_lyric_spacing_uses_the_same_display_text_as_drawing() -> None:
    measure = _measure()
    measure.text_blocks = [
        TextBlock("春-", role="lyric", start=Fraction(0), duration=Fraction(1)),
    ]
    style = PublicationStyle()
    spans = [
        (event.start, event.start + event.duration, 100 + index * 80)
        for index, event in enumerate(measure.events)
    ]
    layout = _measure_text_layout(measure, 0, 500, 0, style, event_spans=spans)[0]
    lane = _lyric_lanes([measure], style)[0]
    spacing_box = lane.items[0].parts[0].ink_box

    assert layout.text == "春"
    assert spacing_box.left == pytest.approx(layout.bbox.x - 100)
    assert spacing_box.width == pytest.approx(layout.bbox.width)


def test_cjk_lyric_core_centers_on_note_and_prefix_bracket_hangs() -> None:
    measure = _measure()
    measure.text_blocks = [
        TextBlock("（春", role="lyric", start=Fraction(0), duration=Fraction(1)),
    ]
    spans = [
        (event.start, event.start + event.duration, 100 + index * 80)
        for index, event in enumerate(measure.events)
    ]
    layout = _measure_text_layout(
        measure, 0, 500, 0, PublicationStyle(), event_spans=spans
    )[0]
    size = layout.font_size
    reg = font_registry()
    ink_left = reg.ink_bounds("（春", size, 500)[0]
    pen_x = layout.bbox.x - ink_left
    prefix_adv = reg.measure("（", size, 500)
    p_ink_right = reg.ink_bounds("（", size, 500)[2]
    c_left, _, c_right, _ = reg.ink_bounds("春", size, 500)
    core_left = pen_x + prefix_adv + c_left
    core_cx = (core_left + pen_x + prefix_adv + c_right) / 2
    assert core_cx == pytest.approx(100, abs=0.3)
    assert pen_x + p_ink_right < core_left


def test_slurs_and_ties_use_tapered_filled_outlines() -> None:
    event = Event("note", Fraction(1), [JianpuPitch(1)], start=Fraction(0))
    start = _Anchor(100, 100, BBox(90, 80, 20, 30), event)
    end = _Anchor(240, 100, BBox(230, 80, 20, 30), event)
    for kind in ("slur", "tie"):
        scene = PublicationScene(400, 300, 0)
        scene.add(_spanner(kind, start, end))
        root = ET.fromstring(scene_to_svg(scene, PublicationStyle()))
        path = next(item for item in root.iter() if item.attrib.get("class") == kind)
        assert path.attrib["d"].endswith("Z")
        assert path.attrib["fill"] == "#171717"
        assert "stroke-width" not in path.attrib
        commands = path.attrib["d"].split()
        # 两端收尖在同一点闭合。量中心厚度时，三次曲线两个控制点各占 3/8。
        assert commands[1:3] == commands[-3:-1]
        if kind == "slur":
            assert commands[3] == commands[10] == "C"
            thickness = (
                3
                / 8
                * (
                    float(commands[12])
                    + float(commands[14])
                    - float(commands[5])
                    - float(commands[7])
                )
            )
            ratio = 0.09
        else:
            ends = [
                float(commands[i - 1])
                for i, token in enumerate(commands)
                if token == "H"
            ]
            assert len(ends) == 2
            thickness = ends[1] - ends[0]
            ratio = 0.07
        assert thickness == pytest.approx(
            PublicationStyle().note_size * ratio, abs=0.001
        )
