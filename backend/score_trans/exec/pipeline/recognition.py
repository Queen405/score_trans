from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ...models.common.errors import RenderError
from ...models.common.messages import LocalizedMessage, msg
from ...models.common.types import (
    IMAGE_SUFFIXES,
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
    PolyphonyMode,
)
from ...models.provenance.schemas import SourceTextAttachment, TextAnchor
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import (
    OmrObserver,
    ProgressCallback,
    report_progress,
)
from ...services.files.file_service import FileService
from ...services.jianpu.conversion import MusicXmlConverter
from ...services.jianpu.recognized_page import prepare_page
from ...services.ocr.core import OCRProvider
from ...services.overlay.overlay_service import OverlayService
from ...services.recognize.pipeline_files import (
    copy_musicxml_output,
    find_omr_file,
    generate_overlay,
    is_musicxml_input,
)
from ...services.recognize.source_links import (
    load_source_map,
    serialize_text_attachments,
    unmapped_omr_warnings,
)
from ...services.render.options import A4LayoutOptions
from ...services.render.publication_pages import RenderedA4FilePage
from ...services.render.render_service import PublicationRenderService
from ...utils.warnings import collect_warnings, dedupe_preserve_order
from ..recognize.actions import RecognizeScoreAction


@dataclass(frozen=True, slots=True)
class _ScoreInput:
    musicxml: Path
    overlay: Path | None = None
    source_map: Path | None = None
    overlay_svg: Path | None = None


@dataclass(slots=True)
class ScorePipelineOutputs:
    musicxml_path: Path
    jianpu_text_path: Path
    pages: list[RenderedA4FilePage]
    ocr_text: str = ""
    overlay_path: Path | None = None
    source_map_path: Path | None = None
    overlay_svg_path: Path | None = None
    omr_path: Path | None = None
    text_anchors: list[TextAnchor] | None = None
    text_attachments: list[SourceTextAttachment] | None = None
    text_hash: str = ""
    warnings: list[LocalizedMessage] = field(default_factory=list)


class FullPipelineAction:
    def __init__(
        self,
        recognizer: RecognizeScoreAction | None = None,
        converter: MusicXmlConverter | None = None,
        renderer: PublicationRenderService | None = None,
        file_service: FileService | None = None,
        overlay_service: OverlayService | None = None,
    ) -> None:
        self.recognizer = recognizer or RecognizeScoreAction()
        self.converter = converter or MusicXmlConverter()
        self.renderer = renderer or PublicationRenderService()
        self.file_service = file_service or FileService()
        self.overlay_service = overlay_service or OverlayService()

    def _prepare_input(
        self,
        source: Path,
        out_dir: Path,
        config: ToolConfig,
        progress_callback: ProgressCallback | None,
        observer: OmrObserver | None,
    ) -> _ScoreInput:
        """直接导入的 MusicXML 没有 OMR 叠加层和原谱映射。"""
        if is_musicxml_input(source):
            report_progress(progress_callback, "convert", 30, msg("progress.importXml"))
            return _ScoreInput(copy_musicxml_output(source, out_dir, source.stem))
        omr_dir = out_dir / "omr"
        report_progress(progress_callback, "omr", 10, msg("progress.prepare"))
        options = {"observer": observer} if observer is not None else {}
        recognized = self.recognizer.execute(source, omr_dir, config, **options)
        report_progress(progress_callback, "omr", 45, msg("progress.recognized"))
        musicxml_path = copy_musicxml_output(Path(recognized), out_dir, source.stem)
        overlay_path, source_map_path = self.overlay_service.find_native_overlay(
            omr_dir
        )
        overlay_svg_path = (
            generate_overlay(self.overlay_service, omr_dir)
            if overlay_path is None
            else None
        )

        return _ScoreInput(
            musicxml_path, overlay_path, source_map_path, overlay_svg_path
        )

    def execute(
        self,
        input_path: str | Path,
        output_dir: str | Path,
        *,
        config: ToolConfig,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        measure_number_mode: MeasureNumberMode = "all",
        layout: A4LayoutOptions | None = None,
        title: str | None = None,
        ocr_provider: OCRProvider | None = None,
        enable_omr_ocr: bool = False,
        progress_callback: ProgressCallback | None = None,
        observer: OmrObserver | None = None,
    ) -> ScorePipelineOutputs:
        source = Path(input_path).resolve()
        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        files = self._prepare_input(
            source, out_dir, config, progress_callback, observer
        )
        # 文字识别始终读取原始图像，保留原谱坐标。
        ocr_image_path = (
            source
            if enable_omr_ocr and source.suffix.lower() in IMAGE_SUFFIXES
            else None
        )
        report_progress(progress_callback, "convert", 55, msg("progress.convert"))
        with collect_warnings() as captured:
            scores = self.converter.build_scores(
                files.musicxml,
                target_key=target_key,
                instrument_profile=instrument_profile,
                image_path=ocr_image_path,
                ocr_provider=ocr_provider,
                **(
                    {"progress_callback": progress_callback}
                    if ocr_image_path is not None and progress_callback is not None
                    else {}
                ),
            )
            source_map = load_source_map(files.source_map)
            document, render_scores, text_attachments = prepare_page(
                scores,
                source,
                source_map,
                with_ocr=ocr_image_path is not None,
                title=title,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
                progress_callback=progress_callback,
            )
            text_path = out_dir / f"{source.stem}_jianpu.txt"
            self.file_service.write_text(text_path, document.text)
            svg_path = out_dir / f"{source.stem}_jianpu.svg"
            report_progress(progress_callback, "render", 82, msg("progress.preview"))
            rendered_pages = self.renderer.render_scores_a4_svg_pages(
                render_scores,
                svg_path,
                title=title or (render_scores[0].title if render_scores else None),
                measure_number_mode=measure_number_mode,
                layout=layout,
            )

            require_rendered_pages(rendered_pages)
            omr_warnings = unmapped_omr_warnings(source_map, document.anchors)
        warnings = dedupe_preserve_order([*captured, *omr_warnings])
        ocr_text = serialize_text_attachments(text_attachments)
        report_progress(progress_callback, "render", 94, msg("progress.rendered"))
        omr_path = find_omr_file(out_dir / "omr")
        return ScorePipelineOutputs(
            musicxml_path=files.musicxml,
            jianpu_text_path=text_path,
            pages=rendered_pages,
            ocr_text=ocr_text,
            overlay_path=files.overlay,
            source_map_path=files.source_map,
            overlay_svg_path=files.overlay_svg,
            omr_path=omr_path,
            text_anchors=document.anchors,
            text_attachments=text_attachments,
            text_hash=document.text_hash,
            warnings=warnings,
        )


def require_rendered_pages(pages: list[RenderedA4FilePage]) -> None:
    if not pages:
        raise RenderError("渲染器未生成任何简谱 SVG 页面")
