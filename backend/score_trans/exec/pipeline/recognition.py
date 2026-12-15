from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ...models.common.errors import RenderError, SystemHeightError
from ...models.common.messages import LocalizedMessage, msg, technical
from ...models.common.types import IMAGE_SUFFIXES
from ...models.pipeline.schemas import PipelineOptions
from ...models.provenance.entities import JianpuDocument
from ...models.score import JianpuScore
from ...models.provenance.schemas import SourceMap, SourceTextAttachment, TextAnchor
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
from ...services.ocr.part_names import supplement_page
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
class PipelineRun:
    """一次识别的运行资源和回调，不能写入乐谱或历史记录。"""

    config: ToolConfig
    options: PipelineOptions = field(default_factory=PipelineOptions)
    enable_omr_ocr: bool = False
    ocr_provider: OCRProvider | None = None
    progress_callback: ProgressCallback | None = None
    observer: OmrObserver | None = None


@dataclass(frozen=True, slots=True)
class _ScoreInput:
    musicxml: Path
    overlay: Path | None = None
    source_map: Path | None = None
    overlay_svg: Path | None = None
    omr: Path | None = None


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
    preview_warning: LocalizedMessage | None = None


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
            musicxml_path,
            overlay_path,
            source_map_path,
            overlay_svg_path,
            find_omr_file(omr_dir),
        )

    def _convert(
        self,
        source: Path,
        files: _ScoreInput,
        run: PipelineRun,
    ) -> tuple[
        JianpuDocument, list[JianpuScore], list[SourceTextAttachment], SourceMap | None
    ]:
        options = run.options
        # 文字识别始终读取原始图像，保留原谱坐标。
        ocr = run.enable_omr_ocr and source.suffix.lower() in IMAGE_SUFFIXES
        progress = run.progress_callback
        scores = self.converter.build_scores(
            files.musicxml,
            target_key=options.target_key,
            instrument_profile=options.instrument_profile,
        )
        names = (
            supplement_page(
                source,
                files.omr or files.source_map,
                scores,
                run.ocr_provider,
                progress,
            )
            if ocr
            else None
        )
        source_map = load_source_map(files.source_map)
        document, render_scores, attachments = prepare_page(
            scores,
            source,
            source_map,
            part_names=names,
            title=options.title,
            accidental_mode=options.accidental_mode,
            polyphony_mode=options.polyphony_mode,
            progress_callback=progress,
        )
        return document, render_scores, attachments, source_map

    def _preview(
        self, scores: list[JianpuScore], output: Path, run: PipelineRun
    ) -> tuple[list[RenderedA4FilePage], LocalizedMessage | None]:
        """仅隔离预览生成。识别、转换、文件保存和任务取消仍按原流程报错。"""
        options = run.options
        warning = None
        report_progress(run.progress_callback, "render", 82, msg("progress.preview"))
        try:
            pages = self.renderer.render_scores_a4_svg_pages(
                scores,
                output,
                title=options.title or (scores[0].title if scores else None),
                measure_number_mode=options.measure_number_mode,
                layout=A4LayoutOptions.from_request(options),
            )
            require_rendered_pages(pages)
        except (InterruptedError, MemoryError):
            raise
        except SystemHeightError as exc:
            pages, warning = [], technical("warning.previewHeight", str(exc))
        except Exception as exc:
            pages, warning = [], technical("warning.previewUnavailable", str(exc))
        report_progress(
            run.progress_callback, "render", 94, warning or msg("progress.rendered")
        )
        return pages, warning

    def execute(
        self,
        input_path: str | Path,
        output_dir: str | Path,
        *,
        run: PipelineRun,
    ) -> ScorePipelineOutputs:
        source = Path(input_path).resolve()
        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        progress = run.progress_callback
        with collect_warnings() as captured:
            files = self._prepare_input(
                source, out_dir, run.config, progress, run.observer
            )
            report_progress(progress, "convert", 55, msg("progress.convert"))
            doc, scores, attachments, source_map = self._convert(source, files, run)
            text_path = out_dir / f"{source.stem}_jianpu.txt"
            self.file_service.write_text(text_path, doc.text)
            pages, preview_warning = self._preview(
                scores, out_dir / f"{source.stem}_jianpu.svg", run
            )
            omr_warnings = unmapped_omr_warnings(source_map, doc.anchors)

        return ScorePipelineOutputs(
            musicxml_path=files.musicxml,
            jianpu_text_path=text_path,
            pages=pages,
            preview_warning=preview_warning,
            ocr_text=serialize_text_attachments(attachments),
            overlay_path=files.overlay,
            source_map_path=files.source_map,
            overlay_svg_path=files.overlay_svg,
            omr_path=files.omr,
            text_anchors=doc.anchors,
            text_attachments=attachments,
            text_hash=doc.text_hash,
            warnings=dedupe_preserve_order([*captured, *omr_warnings]),
        )


def require_rendered_pages(pages: list[RenderedA4FilePage]) -> None:
    if not pages:
        raise RenderError("渲染器未生成任何简谱 SVG 页面")
