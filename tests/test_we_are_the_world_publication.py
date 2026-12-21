from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.playback.playback_timeline import score_parts
from score_trans.models.render.layout import PUBLICATION_ENGINE_VERSION
from score_trans.services.render.engraving.cells import (
    _build_cells,
    _document_chord_layer_style,
)
from score_trans.services.render.engraving.geometry import measure_event_ink
from score_trans.services.render.engraving.line_breaks import _break_systems
from score_trans.services.render.engraving.pagination import (
    _fixed_page_pitches,
    _fixed_pair_pitch,
    _solve_fixed_pagination,
)
from score_trans.services.render.engraving.pitch_layout import pitch_layouts
from score_trans.services.render.engraving.renderer import PublicationRenderer
from score_trans.services.render.engraving.staff_groups import _part_groups
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.options import A4LayoutOptions, RenderOptions
from score_trans.services.render.publication_style import _a4_renderer

FIXTURE = Path(__file__).parent / "fixtures/publication/we-are-world-piano.jianpu"


def _scores():
    return [
        part.score for part in parse_jianpu_parts(FIXTURE.read_text(encoding="utf-8"))
    ]


@pytest.mark.parametrize("part_gap", [0, 75])
@pytest.mark.parametrize("system_gap", [20, 40])
@pytest.mark.parametrize("balanced", [False, True])
def test_piano_paginates_with_the_requested_system_and_part_gaps(
    part_gap: int, system_gap: int, balanced: bool
) -> None:
    scores = _scores()
    assert [score.title for score in scores] == ["we are the world"] * 4
    parts = score_parts(scores)
    assert [sum(len(score.measures) for score in part) for part in parts] == [35, 35]

    renderer = _a4_renderer(
        RenderOptions(title=scores[0].title),
        A4LayoutOptions(
            measures_per_system=5,
            part_gap_percent=part_gap,
            system_gap_percent=system_gap,
            balance_systems=balanced,
        ),
    )
    style = _document_chord_layer_style(parts, renderer.style)
    systems = _break_systems(
        _build_cells(parts, style),
        style,
        len(parts),
        part_groups=_part_groups(parts),
    )
    minimum, paginated = _solve_fixed_pagination(systems, style, show_title=True)

    expected_pages = 1
    assert len(paginated) == expected_pages
    assert sum(len(page) for page in paginated) == 7
    assert all(len(system.cells) == 5 for system in systems)
    for page_systems in paginated:
        pitches = _fixed_page_pitches(page_systems, style, minimum)
        assert pitches == [
            _fixed_pair_pitch(left, right, style, minimum)
            for left, right in zip(page_systems, page_systems[1:])
        ]

    pages = renderer.render_scores(scores, title=scores[0].title)
    assert len(pages) == expected_pages
    assert renderer.style.note_size == RenderOptions().note_font_size
    for page in pages:
        assert not page.scene.geometry_issues
        root = ET.fromstring(page.svg)
        assert root.get("data-engine-version") == PUBLICATION_ENGINE_VERSION
        assert any(
            node.get("aria-label") == "we are the world"
            for node in root.iter()
            if node.get("class") in {"score-title", "continuation-title"}
        )
        assert len(
            [node for node in root.iter() if node.get("class") == "system-brace"]
        ) == len(
            [node for node in root.iter() if node.get("class") == "system-connector"]
        )


def test_piano_allows_eight_measures_per_system_without_page_overflow() -> None:
    scores = _scores()
    parts = score_parts(scores)
    renderer = _a4_renderer(
        RenderOptions(title=scores[0].title),
        A4LayoutOptions(measures_per_system=8),
    )
    style = _document_chord_layer_style(parts, renderer.style)
    systems = _break_systems(
        _build_cells(parts, style),
        style,
        len(parts),
        part_groups=_part_groups(parts),
    )

    assert [len(system.cells) for system in systems] == [8, 8, 8, 8, 3]
    pages = renderer.render_scores(scores, title=scores[0].title)
    assert len(pages) == 1
    assert all(not page.scene.geometry_issues for page in pages)


def test_short_low_octave_chords_keep_stable_height_and_shared_layer_positions() -> (
    None
):
    parts = score_parts(_scores())
    style = _document_chord_layer_style(parts, PublicationStyle())
    heights: dict[int, list[float]] = {}
    layer_gaps: dict[int, list[list[float]]] = {}
    for part in parts:
        for score in part:
            for measure in score.measures:
                for event in measure.events:
                    if len(event.pitches) != 3 or not any(
                        pitch.octave < 0 for pitch in event.pitches
                    ):
                        continue
                    rows = pitch_layouts(event, style)
                    layer_gaps.setdefault(3, []).append(
                        [lower.y - upper.y for upper, lower in zip(rows, rows[1:])]
                    )
                    heights.setdefault(event.duration.denominator, []).append(
                        measure_event_ink(event, style).height
                    )

    all_heights = [height for values in heights.values() for height in values]
    assert all_heights
    assert max(all_heights) <= min(all_heights) * 1.75
    expected_gaps = layer_gaps[3][0]
    assert all(gap == expected_gaps for gap in layer_gaps[3])


def test_page_one_two_beat_chord_uses_layered_lines_under_each_tone() -> None:
    scores = _scores()
    renderer = PublicationRenderer(
        PublicationStyle(measures_per_system=5, chord_layer_gaps=(24.0, 24.0, 24.0))
    )
    page = renderer.render_scores(scores, title=scores[0].title)[0]
    root = ET.fromstring(page.svg)
    chord_groups = [
        node
        for node in root.iter()
        if node.get("class", "").startswith("playback-note source-anchor")
        and node.get("data-note-token") == "q[1+6,+4,]."
    ]
    # The exact token carries the chord's own dots; each tier gets its own
    # short rhythm line, and the octave dots sit below their corresponding tier.
    assert chord_groups
    line_nodes = [
        node for node in root.iter() if "duration-line" in node.get("class", "").split()
    ]
    assert len(line_nodes) >= len(chord_groups) * 3
    assert Counter(node.get("class") for node in root.iter())["octave-dot"] > 0
