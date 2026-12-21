from __future__ import annotations

import json
import re
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TupletSpan,
)
from score_trans.services.render import (
    A4LayoutOptions,
)
from score_trans.services.render.engraving.incremental import RenderPlanCache
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
    render_scores_a4_pages,
)

from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _translate,
)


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
