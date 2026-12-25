"""首页、分谱首小节与续页的调号拍号显示回归。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.services.render.engraving.renderer import PublicationRenderer
from score_trans.services.render.engraving.style import PublicationStyle


@pytest.mark.parametrize(
    ("text", "key", "meter"),
    [
        ("4/4\n1=G 5 6 7 1 |", "1=G", "4/4"),
        ("1=G\n1=C\n4/4\n1 2 3 4 |", "1=C", "4/4"),
        ("title=T\n1=C 3/4\n1 2 3 |", "1=C", "3/4"),
    ],
)
def test_opening_header_uses_first_measure_key_and_meter(
    text: str, key: str, meter: str
) -> None:
    page = PublicationRenderer().render_scores([parse_jianpu_score(text)])[0]
    root = ET.fromstring(page.svg)
    meta = next(node for node in root.iter() if node.get("class") == "score-meta")
    assert meta.get("aria-label") == f"{key}    {meter}    ♩=120"


def test_each_part_shows_distinct_initial_key_and_meter() -> None:
    first = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    second = parse_jianpu_score("1=G\n3/4\n1 2 3 |")
    first.part_index = 0
    second.part_index = 1
    first.part_count = second.part_count = 2

    page = PublicationRenderer().render_scores([first, second])[0]
    root = ET.fromstring(page.svg)
    meta = next(node for node in root.iter() if node.get("class") == "score-meta")
    labels = [
        node.get("aria-label")
        for node in root.iter()
        if node.get("class") == "measure-attribute"
    ]

    assert meta.get("aria-label") == "1=C    4/4    ♩=120"
    assert any("1=G" in (label or "") for label in labels)
    assert any("3/4" in (label or "") for label in labels)


def test_continuation_header_uses_current_page_key_and_meter() -> None:
    opening = "1 2 3 4 | " * 4
    following = "1=G 3/4 1 2 3 | " + "1 2 3 | " * 35
    score = parse_jianpu_score(f"title=Long\n1=C\n4/4\n{opening}{following}")
    style = PublicationStyle(page_width=900, page_height=700, measures_per_system=4)

    pages = PublicationRenderer(style).render_scores([score])

    assert len(pages) > 1
    for page in pages[1:]:
        root = ET.fromstring(page.svg)
        meta = next(
            node for node in root.iter() if node.get("class") == "continuation-meta"
        )
        assert meta.get("aria-label") == "1=G    3/4"
