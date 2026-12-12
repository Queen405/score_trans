from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render import (
    PublicationRenderService,
)
from score_trans.services.render.engraving.cells import _build_cells  # noqa: E402
from score_trans.services.render.engraving.fonts import (
    font_registry,
    publication_text_font,
    publication_text_weight,
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    PublicationPage,
)
from score_trans.services.render.engraving.scene import (
    SceneNode,
)
from score_trans.services.render.engraving.style import PublicationStyle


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


def _bbox(node: ET.Element) -> tuple[float, float, float, float]:
    return tuple(float(value) for value in node.attrib["data-bbox"].split())  # type: ignore[return-value]


def _intrinsic_measure_width(measure: Measure, style: PublicationStyle) -> float:
    return _build_cells([[JianpuScore(measures=[measure])]], style)[0].width


def _ending_nodes(root: ET.Element, class_name: str) -> list[ET.Element]:
    return [node for node in root.iter() if node.attrib.get("class") == class_name]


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
