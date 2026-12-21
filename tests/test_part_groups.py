from __future__ import annotations

import pytest

from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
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


def voice_page(number: int, count: int) -> str:
    return page(number, "V" * count, [None] * count).replace('name="V"', 'name="Voice"')


@pytest.mark.parametrize("first", [True, False])
def test_default_names_inherit_by_number_on_complete_pages(first: bool) -> None:
    from score_trans.domain.score.part_alignment import aligned_parts

    explicit = page(1 if first else 2, "AAB", [1, 1, 0])
    defaults = voice_page(2 if first else 1, 3)
    scores = parse_jianpu_scores(explicit + defaults if first else defaults + explicit)
    assert [s.part_name for s in scores] == list("AABAAB")
    assert [s.part_group for s in scores] == [1, 1, 0] * 2
    tracks = aligned_parts(scores)
    assert len(tracks) == 3
    assert not any(m.absent_part for track in tracks for s in track for m in s.measures)


def test_voice_requires_explicit_group_to_draw_brace() -> None:
    text = voice_page(1, 3)
    for declaration, count in [("", 0), (" group=1", 1)]:
        scores = parse_jianpu_scores(text.replace('"Voice"', '"Voice"' + declaration))
        svg = render_scores_a4_publication_pages(scores)[0].svg
        assert svg.count('class="system-brace"') == count


def test_missing_and_replaced_parts_keep_their_identity() -> None:
    from score_trans.domain.score.part_alignment import aligned_parts

    text = page(1, "AB", [None, None]) + page(2, "AC", [None, None]) + voice_page(3, 1)
    scores = parse_jianpu_scores(text)
    assert scores[-1].part_name == "Voice"
    assert len(aligned_parts(scores)) == 4


def test_voice_placeholder_does_not_override_explicit_conflicts() -> None:
    text = page(1, "AB", [1, 1]) + voice_page(2, 2).replace(
        '"Voice"', '"Voice" group=2'
    )
    assert validate_jianpu_document(text)[0]
    with pytest.raises(ValueError):
        parse_jianpu_scores(text)


def test_default_names_do_not_guess_when_explicit_order_changes() -> None:
    text = page(1, "AB", [None, None]) + page(2, "BA", [None, None]) + voice_page(3, 2)
    assert [s.part_name for s in parse_jianpu_scores(text)[-2:]] == ["Voice", "Voice"]


def test_voice_does_not_copy_a_name_that_moved() -> None:
    text = (page(1, "AV", [None] * 2) + page(2, "VA", [None] * 2)).replace(
        '"V"', '"Voice"'
    )
    assert [s.part_name for s in parse_jianpu_scores(text)] == [
        "A",
        "Voice",
        "Voice",
        "A",
    ]


def test_unrelated_replacement_does_not_disable_other_columns() -> None:
    text = page(1, "AB", [1, 2]) + voice_page(2, 2) + page(3, "AC", [1, 3])
    scores = parse_jianpu_scores(text)
    assert (scores[2].part_name, scores[2].part_group) == ("A", 1)
    assert scores[3].part_name == "Voice"
