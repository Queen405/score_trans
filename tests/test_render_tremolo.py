"""轮指随每个数字定位，附点与减时线保持独立。"""

from __future__ import annotations

import re

import pytest
from score_trans.services.render.engraving.mark_graphics import build_mark_graphic
from score_trans.services.render.engraving.style import PublicationStyle

from tests.fixtures.render_helpers import _root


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


def test_each_chord_row_retains_both_dot_sources() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_score
    from score_trans.domain.provenance import apply_text_anchors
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
