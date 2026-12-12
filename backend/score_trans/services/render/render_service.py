from pathlib import Path

from ...models.common.types import MeasureNumberMode
from ...models.score import JianpuScore
from .engraving.incremental import RenderPlanCache
from .engraving.layout_types import PublicationPage
from .main import render_scores_a4_publication_pages
from .options import A4LayoutOptions, RenderOptions
from .publication_files import (
    render_scores_page_file_to_svg,
    write_rendered_a4_pages_to_files,
)
from .publication_pages import RenderedA4FilePage
from .render_cache import RENDER_PAGE_CACHE, CachedRender, document_hash


class PublicationRenderService:
    """组织完整出版、增量复用和文件输出。三条路径共享同一份版式和小节号配置。"""

    def render_scores_page_svg(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        title: str | None = None,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int | None = 1,
    ) -> Path:
        """按原谱纸张的宽高输出单页，保留多声部之间的纵向关系。"""
        return render_scores_page_file_to_svg(
            scores,
            Path(output_path),
            page_width=page_width,
            page_height=page_height,
            title=title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_scores_a4_svg_pages(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        title: str | None = None,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int | None = 1,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        pages = self.build_scores_a4_publication_pages(
            scores,
            title=title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            layout=layout,
        )
        return self.write_a4_publication_pages(pages, scores, output_path)

    def build_scores_a4_publication_pages(
        self,
        scores: list[JianpuScore],
        title: str | None = None,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int | None = 1,
        layout: A4LayoutOptions | None = None,
        cache_key: str | None = None,
        cache_text: str | None = None,
    ) -> list[PublicationPage]:
        selected_layout = layout or A4LayoutOptions()
        render_options = RenderOptions(
            title=title or (scores[0].title if scores else None),
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )
        if cache_key is None or cache_text is None:
            return render_scores_a4_publication_pages(
                scores, render_options, selected_layout
            )

        # 版式键仅表示纸张与间距。标题、小节号和起始序号也会改变实际输出。
        text_hash = document_hash(
            cache_text,
            repr(
                (
                    selected_layout,
                    render_options.title,
                    render_options.measure_number_mode,
                    render_options.initial_measure_number,
                )
            ),
        )
        previous = RENDER_PAGE_CACHE.get(cache_key)
        if previous is not None and previous.text_hash == text_hash:
            return previous.pages
        plan = previous.plan.fork() if previous is not None else RenderPlanCache()
        pages = render_scores_a4_publication_pages(
            scores,
            render_options,
            selected_layout,
            # Geometry QA only fills the render-map's diagnostics field, which
            # nothing reads: the frontend only consumes syntax diagnostics, and
            # the export endpoints do not go through this path. It costs ~26% of
            # a cold layout, so the interactive display render skips it.
            verify_geometry=False,
            plan_cache=plan,
            out_cache=plan,
        )
        RENDER_PAGE_CACHE.put(
            cache_key, CachedRender(text_hash=text_hash, pages=pages, plan=plan)
        )
        return pages

    def write_a4_publication_pages(
        self,
        pages: list[PublicationPage],
        scores: list[JianpuScore],
        output_path: str | Path,
    ) -> list[RenderedA4FilePage]:
        """Write pages produced by ``build_scores_a4_publication_pages``."""
        return write_rendered_a4_pages_to_files(
            pages,
            scores,
            Path(output_path),
        )
