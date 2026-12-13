from __future__ import annotations

import pytest

from score_trans.domain.parse.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores, parse_jianpu_parts
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.services.render.main import render_scores_a4_publication_pages


def page(number: int, names: str, groups: list[int | None]) -> str:
    rows = [f"// @page {number}"]
    for i, (name, g) in enumerate(zip(names, groups, strict=True), 1):
        suffix = "" if g is None else f" group={g}"
        rows.extend([f'// @part {i} name="{name}"{suffix}', "1 2 3 4 |"])
    return "\n".join(rows) + "\n"


def test_later_groups_apply_to_missing_and_earlier_parts() -> None:
    text = (
        page(1, "BC", [None, None])
        + page(2, "ABC", [1, 4, 4])
        + page(3, "AC", [None, None])
    )
    scores = parse_jianpu_scores(text)
    assert [s.part_group for s in scores] == [4, 4, 1, 4, 4, 1, 4]
    doc = scores_to_jianpu_document(scores)
    assert doc.text.count("group=") == 3
    assert [s.part_group for s in parse_jianpu_scores(doc.text)] == [
        4,
        4,
        1,
        4,
        4,
        1,
        4,
    ]


@pytest.mark.parametrize("groups", [[2, 1], [1, 2, 1], [1, 0, 1], [1, None, 1]])
def test_invalid_order(groups: list[int | None]) -> None:
    text = page(1, "ABCD"[: len(groups)], groups)
    assert validate_jianpu_document(text)[0]
    with pytest.raises(ValueError):
        parse_jianpu_scores(text)
    assert len(parse_jianpu_parts(text, recover=True)) == len(groups)


def test_conflict_and_invalid_numbers() -> None:
    for text in [
        page(1, "A", [1]) + page(2, "A", [2]),
        *(
            page(1, "A", [1]).replace("group=1", "group=" + s)
            for s in ["-1", "1.5", "auto", ""]
        ),
    ]:
        assert validate_jianpu_document(text)[0]
        assert parse_jianpu_parts(text, recover=True)[0].score.measures


def test_nested_brace_is_outside_bracket() -> None:
    s = parse_jianpu_scores(page(1, "ABPPP", [3] * 5))
    p = render_scores_a4_publication_pages(s)[0]
    boxes = {n.attrs.get("class"): n.geometry_bbox for n in p.scene.nodes}
    brace = boxes["system-brace"]
    bracket = boxes["system-bracket group-brace"]
    assert brace and bracket
    assert brace.x + brace.width < bracket.x
    assert p.svg.count('aria-label="P"') == 1
    assert all(f'aria-label="{name}"' in p.svg for name in "AB")


def test_independent_and_manual_split() -> None:
    scores = parse_jianpu_scores(page(1, "PPPPPP", [0, 0, 2, 2, 5, 5]))
    svg = render_scores_a4_publication_pages(scores)[0].svg
    assert svg.count('class="system-brace"') == 2
    assert svg.count('aria-label="P"') == 4


def test_group_roundtrip_positions_and_lyrics() -> None:
    from score_trans.domain.write.musicxml import scores_to_musicxml
    from score_trans.domain.parse.musicxml import musicxml_to_scores

    text = page(1, "ABC", [0, 5, 5]) + "/L: 春 风 又 来/"
    original = parse_jianpu_scores(text)
    xml = scores_to_musicxml(original)
    rows = musicxml_to_scores(xml, target_key="C")
    assert [s.part_group for s in rows] == [0, 5, 5]
    doc = scores_to_jianpu_document(rows, polyphony_mode="preserve")
    assert not validate_jianpu_document(doc.text)[0]
    parsed = parse_jianpu_scores(doc.text)
    assert [s.part_group for s in parsed] == [0, 5, 5]
    assert parsed[2].measures[0].events[0].lyric == "春"


def test_infer_staff_group_on_first_occurrence_only() -> None:
    scores = parse_jianpu_scores(
        page(1, "PP", [None, None]) + page(2, "PP", [None, None])
    )
    for i, score in enumerate(scores):
        score.musicxml_part_id = "P1"
        score.part_staff = str(i % 2 + 1)
    text = scores_to_jianpu_document(scores).text
    assert text.count("group=1") == 2
    assert [s.part_group for s in parse_jianpu_scores(text)] == [1] * 4


@pytest.mark.parametrize(
    "attribute", ["group=1", "group = 1", "group= 1", "group =1", "group\t=\t1"]
)
def test_piano_group_whitespace(attribute: str) -> None:
    text = f'// @page 1 name="blue-bird-advanced-one_page_001.png"\n// @part 1 name="Piano (staff 1)" {attribute}\ntempo=120\n1=Eb\n4/4\nw0 |\n// @part 2 name="Piano (staff 2)" group=1\nw0 |'
    assert not validate_jianpu_document(text)[0]
    scores = parse_jianpu_scores(text)
    assert [s.part_group for s in scores] == [1, 1]
    assert scores_to_jianpu_document(scores).text.count("group=1") == 2
    assert 'class="system-brace"' in render_scores_a4_publication_pages(scores)[0].svg
