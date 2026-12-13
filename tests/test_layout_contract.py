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


def test_render_keeps_only_current_plan_and_reuses_unchanged_rows() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
    from score_trans.services.render.render_cache import RENDER_PAGE_CACHE
    from score_trans.services.render.render_service import PublicationRenderService

    service = PublicationRenderService()
    key = "retention-test"

    def render(text: str) -> RenderPlanCache:
        parts = parse_jianpu_parts(text)
        pages = service.build_scores_a4_publication_pages(
            [part.score for part in parts],
            layout=A4LayoutOptions(measures_per_system=4),
            cache_key=key,
            cache_text=text,
        )
        entry = RENDER_PAGE_CACHE.get(key)
        assert entry is not None
        assert set(entry.plan.page_svgs.values()) == {page.svg for page in pages}
        return entry.plan

    text = "1=C\n4/4\n" + "1 2 3 4 | " * 12
    original = render(text)
    edited = render(text.removesuffix("4 | ") + "3 | ")
    shared = original.rows.keys() & edited.rows.keys()
    assert shared and all(original.rows[k] is edited.rows[k] for k in shared)
    assert len(original.rows) == len(edited.rows) == 3
    short = render("1=C\n4/4\n6 7 1 2 |")
    assert len(short.rows) == len(short.layouts) == len(short.spacings) == 1
