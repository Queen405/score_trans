"""轮指随每个数字定位，附点与减时线保持独立。"""

from __future__ import annotations


from tests.fixtures.render_helpers import _root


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
