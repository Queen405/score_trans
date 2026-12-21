"""Verify sparse editor anchors against individual rendered glyphs."""

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.sources.provenance import apply_text_anchors
from score_trans.models.provenance.schemas import TextAnchor
from score_trans.services.render.main import render_score_svg
from score_trans.services.render.source_ranges import _tag_score_source_page


def _render(text: str, spans: list[tuple[int, int, str]]) -> list[ET.Element]:
    score = parse_jianpu_score(text)
    anchors = [
        TextAnchor(source_id=f"s1:i{i}", start_utf16=start, end_utf16=end, role=role)
        for i, (start, end, role) in enumerate(spans, 1)
    ]
    apply_text_anchors(score, list(reversed(anchors)))
    _tag_score_source_page(score, 3)
    return list(ET.fromstring(render_score_svg(score)).iter())


@pytest.mark.parametrize(
    ("prefix", "role", "expected"),
    [
        ("^t ^l", "ornament", "tremolo"),
        ("^> ^.", "articulation", "staccato"),
    ],
)
def test_inserted_mark_does_not_steal_source(
    prefix: str, role: str, expected: str
) -> None:
    nodes = _render(prefix + " 1 2 3 4 |", [(3, 5, role)])
    marks = {
        n.get("data-mark"): n.get("data-source-ids")
        for n in nodes
        if "performance-mark" in n.get("class", "").split()
    }
    assert len(marks) == 2
    assert marks[expected] == "p3|s1:i1"
    assert list(marks.values()).count(None) == 1


def test_chord_source_order_and_unmapped_tone() -> None:
    nodes = _render(
        "[1+#3+b5] 2 3 4 |",
        [(3, 4, "accidental"), (6, 7, "accidental"), (4, 5, "note")],
    )
    ids = {
        n.get("aria-label"): n.get("data-source-ids")
        for n in nodes
        if n.get("class") in ("accidental", "note")
    }
    assert ids["♭"] == "p3|s1:i2"
    assert ids["♯"] == "p3|s1:i1"
    assert ids["1"] is None and ids["5"] is None
    assert any(
        n.get("aria-label") == "3" and n.get("data-source-ids") == "p3|s1:i3"
        for n in nodes
    )


@pytest.mark.parametrize("prefix", ["", "^."])
def test_only_second_dot_has_source(prefix: str) -> None:
    start = len(prefix) + 2
    nodes = _render(prefix + "1.. s2 3 4 |", [(start, start + 1, "augmentation_dot")])
    assert [
        n.get("data-source-ids") for n in nodes if n.get("class") == "rhythm-dot"
    ] == [None, "p3|s1:i1"]


def test_tuplet_member_owns_its_mark_and_pitch() -> None:
    text = "h$^l 1 ^t ^l [2+5] 3$ 1 2 |"
    start = text.rindex("^l")
    second = text.index("2")
    nodes = _render(
        text, [(start, start + 2, "ornament"), (second, second + 1, "note")]
    )
    marks = [
        n.get("data-source-ids")
        for n in nodes
        if n.get("data-mark") == "tremolo" and "performance-mark" in n.get("class", "")
    ]
    assert marks == [None, "p3|s1:i1", "p3|s1:i1"]
    assert [
        n.get("aria-label")
        for n in nodes
        if n.get("class") == "note" and n.get("data-source-ids") == "p3|s1:i2"
    ] == ["2"]


def test_mark_anchors_can_arrive_in_reverse_order() -> None:
    nodes = _render("^t ^l 1 2 3 4 |", [(0, 2, "ornament"), (3, 5, "ornament")])
    assert {
        n.get("data-mark"): n.get("data-source-ids")
        for n in nodes
        if "performance-mark" in n.get("class", "").split()
    } == {"turn": "p3|s1:i1", "tremolo": "p3|s1:i2"}


@pytest.mark.parametrize(
    ("text", "token", "role"),
    [
        ("^l                 1 2 3 4 |", "^l", "ornament"),
        ("^l ^> ^. ^f ^r ^- ^t 1 2 3 4 |", "^l", "ornament"),
        ("^t ^l 1 2 3 4 |", "^l", "ornament"),
        ("1.. s2 3 4 |", ".", "augmentation_dot"),
        ("1 (h$2 3 4$) 5 |", ")", "slur"),
        ("[1+#3+b5] 2 3 4 |", "#", "accidental"),
    ],
)
def test_rewrite_preserves_exact_source(text: str, token: str, role: str) -> None:
    from score_trans.domain.write.jianpu_text import score_to_jianpu_document

    start = text.rindex(token)
    score = parse_jianpu_score(text)
    anchor = TextAnchor(
        source_id="s1:i10", role=role, start_utf16=start, end_utf16=start + len(token)
    )
    apply_text_anchors(score, [anchor])
    doc = score_to_jianpu_document(score)
    (actual,) = doc.anchors
    assert actual.source_id == anchor.source_id
    assert actual.start_utf16 == doc.text.rindex(token)
    assert doc.text[actual.start_utf16 : actual.end_utf16] == token


def test_overridden_dynamic_does_not_borrow_source() -> None:
    nodes = _render(r"\p \f 1 2 3 4 |", [(0, 2, "dynamic")])
    (dynamic,) = [n for n in nodes if n.get("class") == "dynamic"]
    assert dynamic.get("aria-label") == "f"
    assert dynamic.get("data-source-ids") is None


@pytest.mark.parametrize("body", [r"\p \f1 2 3 4 |", r"\p h$\f 1 2 3$ 4 5 |"])
def test_inline_dynamic_preserves_pending_source_for_next_note(body: str) -> None:
    nodes = _render(body, [(0, 2, "dynamic")])
    assert [
        (n.get("aria-label"), n.get("data-source-ids"))
        for n in nodes
        if n.get("class") == "dynamic"
    ] == [("f", None), ("p", "p3|s1:i1")]


@pytest.mark.parametrize(
    ("start", "end", "role"),
    [(r"\<", r"\!", "wedge"), (r"\8+", r"\8!", "octave-shift")],
)
def test_batch_range_endpoints_keep_page(start: str, end: str, role: str) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )
    from score_trans.services.render.batch import BatchPublication
    from score_trans.services.render.main import render_scores_a4_pages

    pages = []
    for page, token in enumerate((start, end)):
        text = f"{start} 1 2 3 4 {end} |"
        offset = text.index(token)
        anchor = TextAnchor(
            source_id="s1:i10",
            role=role,
            start_utf16=offset,
            end_utf16=offset + len(token),
        )
        pages.append(
            BatchRenderPageRequest(
                jianpu_text=text, source_page_index=page, text_anchors=[anchor]
            )
        )
    scores = BatchPublication(None, None, None)._build_batch_scores(
        BatchRenderRequest(pages=pages)
    )
    root = ET.fromstring(render_scores_a4_pages(scores)[0].svg)
    assert {
        n.get("data-source-ids")
        for n in root.iter()
        if n.get("data-source-role") == role
    } == {"p0|s1:i10", "p1|s1:i10"}
