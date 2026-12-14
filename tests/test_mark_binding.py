"""Verify sparse editor anchors against individual rendered glyphs."""

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.provenance import apply_text_anchors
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


def test_overridden_dynamic_does_not_borrow_source() -> None:
    nodes = _render(r"\p \f 1 2 3 4 |", [(0, 2, "dynamic")])
    (dynamic,) = [n for n in nodes if n.get("class") == "dynamic"]
    assert dynamic.get("aria-label") == "f"
    assert dynamic.get("data-source-ids") is None


@pytest.mark.parametrize("body", [r"\p \f1 2 3 4 |", r"\p h$\f 1 2 3$ 4 5 |"])
def test_inline_dynamic_consumes_pending_dynamic(body: str) -> None:
    nodes = _render(body, [(0, 2, "dynamic")])
    assert [
        (n.get("aria-label"), n.get("data-source-ids"))
        for n in nodes
        if n.get("class") == "dynamic"
    ] == [("f", None)]
