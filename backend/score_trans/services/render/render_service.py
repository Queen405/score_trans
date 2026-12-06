from pathlib import Path

from ...models.common.types import MeasureNumberMode
from ...models.score import JianpuScore
from .main import (
    RenderedA4FilePage,
    RenderedA4Page,
    render_jianpu_file_to_svg,
    render_jianpu_page_file_to_svg,
    render_score_a4_pages_to_files,
    render_score_file_to_svg,
    render_score_page_file_to_svg,
    render_scores_a4_page_results_to_files,
    render_scores_a4_pages,
    render_scores_a4_publication_pages,
    render_scores_a4_pages_to_files,
    render_scores_file_to_svg,
    render_scores_page_file_to_svg,
    write_rendered_a4_pages_to_files,
)
from .options import A4LayoutOptions, RenderOptions
from .engraving.incremental import RenderPlanCache
from .render_cache import CachedRender, RENDER_PAGE_CACHE, document_hash


def _layout(
    content_scale_percent: int,
    system_gap_percent: int,
    short_note_gap_percent: int,
    beat_gap_percent: int,
    break_beams_at_beat: bool = False,
    measures_per_system: int = 0,
) -> A4LayoutOptions:
    return A4LayoutOptions(
        content_scale_percent=content_scale_percent,
        system_gap_percent=system_gap_percent,
        short_note_gap_percent=short_note_gap_percent,
        beat_gap_percent=beat_gap_percent,
        break_beams_at_beat=break_beams_at_beat,
        measures_per_system=measures_per_system,
    )


def _select_layout(
    layout: A4LayoutOptions | None,
    content_scale_percent: int,
    system_gap_percent: int,
    short_note_gap_percent: int,
    beat_gap_percent: int,
    break_beams_at_beat: bool,
    measures_per_system: int,
) -> A4LayoutOptions:
    return layout or _layout(
        content_scale_percent,
        system_gap_percent,
        short_note_gap_percent,
        beat_gap_percent,
        break_beams_at_beat,
        measures_per_system,
    )


class PublicationRenderService:
    def render_score_svg(
        self,
        score: JianpuScore,
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        return render_score_file_to_svg(
            score,
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_score_page_svg(
        self,
        score: JianpuScore,
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        return render_score_page_file_to_svg(
            score,
            Path(output_path),
            page_width=page_width,
            page_height=page_height,
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_scores_svg(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        """多声部版本，与 render_score_svg 对应。"""
        return render_scores_file_to_svg(
            scores,
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_scores_page_svg(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        """多声部版本，与 render_score_page_svg 对应。"""
        return render_scores_page_file_to_svg(
            scores,
            Path(output_path),
            page_width=page_width,
            page_height=page_height,
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_score_a4_svg_pages(
        self,
        score: JianpuScore,
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        return render_score_a4_pages_to_files(
            score,
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            layout=_select_layout(
                layout,
                content_scale_percent,
                system_gap_percent,
                short_note_gap_percent,
                beat_gap_percent,
                break_beams_at_beat,
                measures_per_system,
            ),
        )

    def render_scores_a4_svg_pages(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        return render_scores_a4_pages_to_files(
            scores,
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            layout=_select_layout(
                layout,
                content_scale_percent,
                system_gap_percent,
                short_note_gap_percent,
                beat_gap_percent,
                break_beams_at_beat,
                measures_per_system,
            ),
        )

    def build_scores_a4_publication_pages(
        self,
        scores: list[JianpuScore],
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        cache_key: str | None = None,
        cache_text: str | None = None,
    ):
        """Lay out once and keep full pages, for callers that also write files.

        With ``cache_key`` the result is memoised by document hash: an unchanged
        document returns the previous pages directly, and a changed one reuses
        the previous per-row caches so only affected rows are redrawn.
        """
        mode = measure_number_mode or (
            "none" if show_measure_numbers is False else "all"
        )
        if cache_key is None or cache_text is None:
            return render_scores_a4_publication_pages(
                scores,
                RenderOptions(
                    title=title or (scores[0].title if scores else None),
                    show_measure_numbers=mode != "none",
                    measure_number_mode=mode,
                    initial_measure_number=initial_measure_number,
                ),
                _select_layout(
                    layout,
                    content_scale_percent,
                    system_gap_percent,
                    short_note_gap_percent,
                    beat_gap_percent,
                    break_beams_at_beat,
                    measures_per_system,
                ),
            )
        selected_layout = _select_layout(
            layout,
            content_scale_percent,
            system_gap_percent,
            short_note_gap_percent,
            beat_gap_percent,
            break_beams_at_beat,
            measures_per_system,
        )
        render_options = RenderOptions(
            title=title or (scores[0].title if scores else None),
            show_measure_numbers=mode != "none",
            measure_number_mode=mode,
            initial_measure_number=initial_measure_number,
        )
        # Every parameter that can change the output must be in the identity,
        # otherwise two different requests would share one cached render.
        text_hash = document_hash(
            cache_text,
            repr(
                (
                    selected_layout,
                    render_options.title,
                    render_options.show_measure_numbers,
                    render_options.measure_number_mode,
                    render_options.initial_measure_number,
                )
            ),
        )
        previous = RENDER_PAGE_CACHE.get(cache_key)
        if previous is not None and previous.text_hash == text_hash:
            return previous.pages
        plan = previous.plan if previous is not None else RenderPlanCache()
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
        pages,
        scores: list[JianpuScore],
        output_path: str | Path,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        """Write pages produced by ``build_scores_a4_publication_pages``."""
        return write_rendered_a4_pages_to_files(
            pages,
            scores,
            Path(output_path),
            layout=layout,
        )

    def build_scores_a4_svg_pages(
        self,
        scores: list[JianpuScore],
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4Page]:
        mode = measure_number_mode or (
            "none" if show_measure_numbers is False else "all"
        )
        return render_scores_a4_pages(
            scores,
            RenderOptions(
                title=title or (scores[0].title if scores else None),
                show_measure_numbers=mode != "none",
                measure_number_mode=mode,
                initial_measure_number=initial_measure_number,
            ),
            _select_layout(
                layout,
                content_scale_percent,
                system_gap_percent,
                short_note_gap_percent,
                beat_gap_percent,
                break_beams_at_beat,
                measures_per_system,
            ),
        )

    def render_scores_a4_svg_page_results(
        self,
        scores: list[JianpuScore],
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        playback_group_offset: int = 0,
        playback_tick_offset: int = 0,
        show_title: bool = True,
        page_index_offset: int = 0,
    ) -> list[RenderedA4FilePage]:
        return render_scores_a4_page_results_to_files(
            scores,
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            layout=_select_layout(
                layout,
                content_scale_percent,
                system_gap_percent,
                short_note_gap_percent,
                beat_gap_percent,
                break_beams_at_beat,
                measures_per_system,
            ),
            playback_group_offset=playback_group_offset,
            playback_tick_offset=playback_tick_offset,
            show_title=show_title,
            page_index_offset=page_index_offset,
        )

    def render_text_svg(
        self,
        input_path: str | Path,
        output_path: str | Path,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        return render_jianpu_file_to_svg(
            Path(input_path),
            Path(output_path),
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def render_text_page_svg(
        self,
        input_path: str | Path,
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        title: str | None = None,
        show_measure_numbers: bool | None = None,
        measure_number_mode: MeasureNumberMode | None = None,
        initial_measure_number: int | None = 1,
    ) -> Path:
        return render_jianpu_page_file_to_svg(
            Path(input_path),
            Path(output_path),
            page_width=page_width,
            page_height=page_height,
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )
