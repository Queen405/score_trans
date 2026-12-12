from __future__ import annotations

from dataclasses import fields

from score_trans.models.render.layout import A4LayoutRequest
from score_trans.services.render.options import A4LayoutOptions
from score_trans.services.render.engraving.incremental import RenderPlanCache


def test_every_layout_field_is_consumed() -> None:
    assert set(A4LayoutRequest.model_fields) == {
        f"jianpu_{f.name}" for f in fields(A4LayoutOptions)
    }
    for value in (0.0000001, 8.1234567, 8.1234568):
        request = A4LayoutRequest(jianpu_margin_top_mm=value, jianpu_note_weight=530)
        layout = A4LayoutOptions.from_request(request)
        assert layout.note_weight == 530
        assert layout.key.split(":")[6] == ("0.0000001" if value < 1 else str(value))


def test_concurrent_layouts_do_not_publish_partial_cache_entries() -> None:
    original = RenderPlanCache(page_svgs={"base": "<svg/>"})
    left, right = original.fork(), original.fork()
    left.put_page_svg("first", "left")
    right.page_svgs.clear()
    assert original.page_svgs == {"base": "<svg/>"}
    assert left.page_svgs == {"base": "<svg/>", "first": "left"}
