"""均衡排版的整曲缩放和分组间距。"""

from __future__ import annotations

import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.models.common.errors import SystemHeightError
from score_trans.services.render.main import render_scores_a4_publication_pages
from score_trans.services.render.options import A4LayoutOptions


def _orchestra(count: int, layout: A4LayoutOptions):
    text = "\n".join(
        f'// @part {i} name="P{i}" group={(i + 1) // 2}\n1 2 3 4 | 5 6 7 1 | 1 2 3 4 | 1 2 3 4 | 1 2 3 4 | 1 2 3 4 |'
        for i in range(1, count + 1)
    )
    return render_scores_a4_publication_pages(parse_jianpu_scores(text), layout=layout)


def test_tall_orchestra_fits_without_changing_paper_or_breaks() -> None:
    with pytest.raises(SystemHeightError):
        _orchestra(36, A4LayoutOptions(measures_per_system=3, balance_systems=False))
    pages = _orchestra(36, A4LayoutOptions(measures_per_system=3))
    assert len(pages) == 2
    assert len({p.scene.coordinate_scale for p in pages}) == 1
    for page in pages:
        assert page.scene.coordinate_scale < 0.88
        assert page.scene.height == pytest.approx(1754)
        assert not any(i["kind"] == "page-overflow" for i in page.scene.geometry_issues)


@pytest.mark.parametrize("target", [50, 75, 90, 100])
def test_orchestra_fill_uses_physical_page_height(target: int) -> None:
    layout = A4LayoutOptions(measures_per_system=3, page_fill_percent=target)
    pages = _orchestra(19, layout)
    assert len({p.scene.coordinate_scale for p in pages}) == 1
    for page in pages:
        scene = page.scene
        bottom = (
            max(
                float(n.attrs["y2"])
                for n in scene.nodes
                if n.attrs.get("class") == "system-connector"
            )
            * scene.coordinate_scale
        )
        top = layout.margin_top_mm * 1240 / 210
        assert (bottom - top) / scene.height == pytest.approx(
            min(
                target / 100, 1 - (layout.margin_top_mm + layout.margin_bottom_mm) / 297
            ),
            abs=0.025,
        )
        if scene.coordinate_scale < layout.content_scale * 0.9:
            assert "reduced-score" in scene.layout_features


def test_solo_fill_target_moves_last_system() -> None:
    scores = parse_jianpu_scores("1 2 3 4 | " * 24)

    def bottom(target: int) -> float:
        layout = A4LayoutOptions(measures_per_system=4, page_fill_percent=target)
        scene = render_scores_a4_publication_pages(scores, layout=layout)[0].scene
        return (
            max(box.y + box.height for box in scene.measure_boxes)
            * scene.coordinate_scale
        )

    assert bottom(90) > bottom(70) + 150
