from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...domain.accidentals import score_with_accidental_mode
from ...domain.text_attachments import (
    apply_ocr_score_metadata,
    build_source_text_attachments,
    parse_ocr_tempo,
)
from ...domain.voices import preserve_voice_scores
from ...domain.write.jianpu_text import scores_to_jianpu_document
from ...models.common.errors import MissingFileError, RenderError
from ...models.common.messages import LocalizedMessage, msg
from ...models.common.protocols import UploadFileLike
from ...models.common.types import (
    IMAGE_SUFFIXES,
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
    PolyphonyMode,
)
from ...models.convert.schemas import MusicXmlNotationOptions
from ...models.pipeline.schemas import PipelineResponse
from ...models.provenance.schemas import SourceMap, SourceTextAttachment, TextAnchor
from ...models.render.layout import (
    DEFAULT_NOTE_WEIGHT,
    DEFAULT_RENDER_NOTE_FONT,
    NoteFont,
    a4_layout_key,
)
from ...models.render.schemas import RenderedSvgPage
from ...models.score import TextBlock
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import (
    OmrObservation,
    OmrObserver,
    ProgressCallback,
    report_progress,
)
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.files.file_service import FileService
from ...services.files.image_info import image_dimensions
from ...services.files.upload_service import UploadService
from ...services.ocr.core import OCRProvider
from ...services.overlay.overlay_service import (
    OverlayService,
    find_unanchored_source_ids,
)
from ...services.recognize.audiveris_service import read_audiveris_musicxml
from ...services.render.options import A4LayoutOptions
from ...services.render.render_service import PublicationRenderService
from ...services.settings.settings_service import SettingsService
from ...utils.warnings import collect_warnings, dedupe_preserve_order, localized_warning
from ..api_key_check import ensure_ocr_api_key_or_raise
from ..convert.actions import MusicXmlToJianpuAction
from ..recognize.actions import RecognizeScoreAction
from ..tasks.actions import TaskActions
from ..tasks.background import schedule_omr_task
from ..tasks.recognition import RecognitionTrace

logger = logging.getLogger(__name__)

_MUSICXML_SUFFIXES: frozenset[str] = frozenset({".musicxml", ".mxl", ".xml"})


def pipeline_layout_options(
    *,
    content_scale_percent: int,
    system_gap_percent: int,
    short_note_gap_percent: int,
    beat_gap_percent: int,
    break_beams_at_beat: bool,
    measures_per_system: int,
    margin_top_mm: float,
    margin_bottom_mm: float,
    margin_left_mm: float,
    margin_right_mm: float,
    header_gap_mm: float,
    footer_protection_mm: float,
    note_size_percent: int,
    lyric_size_percent: int,
    title_size_percent: int,
    annotation_size_percent: int,
    part_gap_percent: int,
    voice_gap_percent: int,
    lyric_line_gap_percent: int,
    lyric_note_gap_percent: int,
    balance_systems: bool = True,
    note_font: NoteFont = DEFAULT_RENDER_NOTE_FONT,
    note_weight: int = DEFAULT_NOTE_WEIGHT,
    system_gap_px: float | None = None,
    part_gap_px: float | None = None,
    voice_gap_px: float | None = None,
    lyric_line_gap_px: float | None = None,
    lyric_note_gap_px: float | None = None,
) -> A4LayoutOptions:
    return A4LayoutOptions(
        content_scale_percent=content_scale_percent,
        system_gap_percent=system_gap_percent,
        short_note_gap_percent=short_note_gap_percent,
        beat_gap_percent=beat_gap_percent,
        break_beams_at_beat=break_beams_at_beat,
        measures_per_system=measures_per_system,
        margin_top_mm=margin_top_mm,
        margin_bottom_mm=margin_bottom_mm,
        margin_left_mm=margin_left_mm,
        margin_right_mm=margin_right_mm,
        header_gap_mm=header_gap_mm,
        footer_protection_mm=footer_protection_mm,
        note_font=note_font,
        note_weight=note_weight,
        note_size_percent=note_size_percent,
        lyric_size_percent=lyric_size_percent,
        title_size_percent=title_size_percent,
        annotation_size_percent=annotation_size_percent,
        part_gap_percent=part_gap_percent,
        voice_gap_percent=voice_gap_percent,
        lyric_line_gap_percent=lyric_line_gap_percent,
        lyric_note_gap_percent=lyric_note_gap_percent,
        balance_systems=balance_systems,
        system_gap_px=system_gap_px,
        part_gap_px=part_gap_px,
        voice_gap_px=voice_gap_px,
        lyric_line_gap_px=lyric_line_gap_px,
        lyric_note_gap_px=lyric_note_gap_px,
    )


@dataclass(slots=True)
class ScorePipelineOutputs:
    input_path: Path
    musicxml_path: Path
    jianpu_text_path: Path
    jianpu_svg_paths: list[Path]
    render_map_paths: list[Path]
    ocr_text: str = ""
    overlay_path: Path | None = None
    source_map_path: Path | None = None
    overlay_svg_path: Path | None = None
    omr_path: Path | None = None
    text_anchors: list[TextAnchor] | None = None
    text_attachments: list[SourceTextAttachment] | None = None
    text_hash: str = ""
    warnings: list[LocalizedMessage] = field(default_factory=list)

    @property
    def jianpu_svg_path(self) -> Path:
        _require_rendered_pages(self.jianpu_svg_paths)
        return self.jianpu_svg_paths[0]


class FullPipelineAction:
    def __init__(
        self,
        recognizer: RecognizeScoreAction | None = None,
        converter: MusicXmlToJianpuAction | None = None,
        renderer: PublicationRenderService | None = None,
        file_service: FileService | None = None,
        overlay_service: OverlayService | None = None,
    ) -> None:
        self.recognizer = recognizer or RecognizeScoreAction()
        self.converter = converter or MusicXmlToJianpuAction()
        self.renderer = renderer or PublicationRenderService()
        self.file_service = file_service or FileService()
        self.overlay_service = overlay_service or OverlayService()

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
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        content_scale_percent: int = 80,
        system_gap_percent: int = 50,
        short_note_gap_percent: int = 20,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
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
        omr_dir = out_dir / "omr"
        overlay_path: Path | None = None
        source_map_path: Path | None = None
        overlay_svg_path: Path | None = None
        if _is_musicxml_input(source):
            # 导入已有 MusicXML：跳过 OMR，直接用输入文件进入转换+渲染。
            report_progress(progress_callback, "convert", 30, msg("progress.importXml"))
            musicxml_path = _copy_musicxml_output(source, out_dir, source.stem)
        else:
            report_progress(progress_callback, "omr", 10, msg("progress.prepare"))
            options = {"observer": observer} if observer is not None else {}
            recognized = self.recognizer.execute(source, omr_dir, config, **options)
            report_progress(progress_callback, "omr", 45, msg("progress.recognized"))
            musicxml_path = _copy_musicxml_output(
                Path(recognized), out_dir, source.stem
            )
            overlay_path, source_map_path = self.overlay_service.find_native_overlay(
                omr_dir
            )
            overlay_svg_path = (
                _generate_overlay(self.overlay_service, omr_dir)
                if overlay_path is None
                else None
            )
        # The compatibility flag controls Python OCR on the original raster image.
        ocr_image_path = source if enable_omr_ocr and _is_ocr_image(source) else None
        report_progress(progress_callback, "convert", 55, msg("progress.convert"))
        with collect_warnings() as captured:
            scores = self.converter.build_scores(
                musicxml_path,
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
            source_map = _load_source_map(source_map_path)
            text_attachments = (
                build_source_text_attachments(
                    _visible_ocr_blocks(scores[0].text_blocks),
                    scores[0],
                    source_map,
                    image_size=_source_image_size(source),
                )
                if scores
                else []
            )
            if ocr_image_path is not None:
                apply_ocr_score_metadata(scores, text_attachments)
            if title:
                for score in scores:
                    score.title = title
            report_progress(progress_callback, "convert", 72, msg("progress.draft"))
            text_path = out_dir / f"{source.stem}_jianpu.txt"
            document = scores_to_jianpu_document(
                scores,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
            )
            self.file_service.write_text(text_path, document.text)
            render_scores = [
                score_with_accidental_mode(score, accidental_mode=accidental_mode)
                for score in (
                    preserve_voice_scores(scores)
                    if polyphony_mode == "preserve"
                    else scores
                )
            ]
            svg_path = out_dir / f"{source.stem}_jianpu.svg"
            report_progress(progress_callback, "render", 82, msg("progress.preview"))
            rendered_pages = self.renderer.render_scores_a4_svg_pages(
                render_scores,
                svg_path,
                title=title or (render_scores[0].title if render_scores else None),
                show_measure_numbers=show_measure_numbers,
                measure_number_mode=measure_number_mode,
                content_scale_percent=content_scale_percent,
                system_gap_percent=system_gap_percent,
                short_note_gap_percent=short_note_gap_percent,
                beat_gap_percent=beat_gap_percent,
                break_beams_at_beat=break_beams_at_beat,
                measures_per_system=measures_per_system,
                layout=layout,
            )
            svg_paths = _rendered_page_paths(rendered_pages)
            _require_rendered_pages(svg_paths)
            _warn_unanchored_source_elements(source_map, document.anchors)
        omr_warnings = _unmapped_omr_warnings(source_map, document.anchors)
        warnings = dedupe_preserve_order([*captured, *omr_warnings])
        ocr_text = _serialize_text_attachments(text_attachments)
        report_progress(progress_callback, "render", 94, msg("progress.rendered"))
        omr_path = _find_omr_file(out_dir / "omr")
        return ScorePipelineOutputs(
            input_path=source,
            musicxml_path=musicxml_path,
            jianpu_text_path=text_path,
            jianpu_svg_paths=svg_paths,
            render_map_paths=[
                page.render_map_path
                for page in rendered_pages
                if page.render_map_path is not None
            ],
            ocr_text=ocr_text,
            overlay_path=overlay_path,
            source_map_path=source_map_path,
            overlay_svg_path=overlay_svg_path,
            omr_path=omr_path,
            text_anchors=document.anchors,
            text_attachments=text_attachments,
            text_hash=document.text_hash,
            warnings=warnings,
        )


class PipelineActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        settings: SettingsService | None = None,
        pipeline: FullPipelineAction | None = None,
        file_service: FileService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.settings = settings or SettingsService()
        self.pipeline = pipeline or FullPipelineAction()
        self.file_service = file_service or FileService()

    def run_pipeline(
        self,
        file: UploadFileLike,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        title: str | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> PipelineResponse:
        input_path = self.save_upload(file)
        return self.run_pipeline_from_path(
            input_path,
            target_key=target_key,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
            instrument_profile=instrument_profile,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            content_scale_percent=content_scale_percent,
            system_gap_percent=system_gap_percent,
            short_note_gap_percent=short_note_gap_percent,
            beat_gap_percent=beat_gap_percent,
            break_beams_at_beat=break_beams_at_beat,
            measures_per_system=measures_per_system,
            title=title,
            progress_callback=progress_callback,
        )

    def save_upload(self, file: UploadFileLike) -> Path:
        file_id = self.uploads.save(file)
        input_path = self.uploads.get_path(file_id)
        if not input_path:
            raise FileNotFoundError("文件保存失败")
        return input_path

    async def submit_pipeline_task_by_file_id(
        self,
        app: Any,
        file_id: str,
        *,
        tasks: TaskActions,
        history_page_id: int | None = None,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        title: str | None = None,
    ) -> TaskSubmitResponse:
        input_path = self.uploads.get_path(file_id)
        if not input_path or not input_path.exists():
            raise MissingFileError(file_id)
        enable_omr_ocr = self.settings.get_bool("enable_omr_ocr", True)
        if enable_omr_ocr:
            ensure_ocr_api_key_or_raise()
        task_id = tasks.create_task()
        trace = (
            await asyncio.to_thread(
                RecognitionTrace, task_id, history_page_id, file_id, "omr"
            )
            if history_page_id is not None
            else None
        )

        def observe(event: OmrObservation) -> None:
            if trace is not None:
                trace.observe(event)

        def action(progress: ProgressCallback):
            return self.run_pipeline_from_path(
                input_path,
                target_key=target_key,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
                instrument_profile=instrument_profile,
                show_measure_numbers=show_measure_numbers,
                measure_number_mode=measure_number_mode,
                content_scale_percent=content_scale_percent,
                system_gap_percent=system_gap_percent,
                short_note_gap_percent=short_note_gap_percent,
                beat_gap_percent=beat_gap_percent,
                break_beams_at_beat=break_beams_at_beat,
                measures_per_system=measures_per_system,
                layout=layout,
                title=title,
                enable_omr_ocr=enable_omr_ocr,
                progress_callback=progress,
                **({"observer": observe} if trace is not None else {}),
            )

        schedule_omr_task(app, task_id, tasks, action, self.settings, trace)
        return TaskSubmitResponse(task_id=task_id)

    async def submit_pipeline_task(
        self,
        app: Any,
        file: UploadFileLike,
        *,
        tasks: TaskActions,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        title: str | None = None,
    ) -> TaskSubmitResponse:
        enable_omr_ocr = self.settings.get_bool("enable_omr_ocr", False)
        if enable_omr_ocr:
            ensure_ocr_api_key_or_raise()
        input_path = await asyncio.to_thread(self.save_upload, file)
        task_id = tasks.create_task()

        def action(progress: ProgressCallback):
            return self.run_pipeline_from_path(
                input_path,
                target_key=target_key,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
                instrument_profile=instrument_profile,
                show_measure_numbers=show_measure_numbers,
                measure_number_mode=measure_number_mode,
                content_scale_percent=content_scale_percent,
                system_gap_percent=system_gap_percent,
                short_note_gap_percent=short_note_gap_percent,
                beat_gap_percent=beat_gap_percent,
                break_beams_at_beat=break_beams_at_beat,
                measures_per_system=measures_per_system,
                layout=layout,
                title=title,
                enable_omr_ocr=enable_omr_ocr,
                progress_callback=progress,
            )

        schedule_omr_task(app, task_id, tasks, action, self.settings)
        return TaskSubmitResponse(task_id=task_id)

    def run_pipeline_from_path(
        self,
        input_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        measures_per_system: int = 0,
        layout: A4LayoutOptions | None = None,
        title: str | None = None,
        enable_omr_ocr: bool | None = None,
        progress_callback: ProgressCallback | None = None,
        observer: OmrObserver | None = None,
    ) -> PipelineResponse:
        config = self.settings.load()
        if enable_omr_ocr is None:
            enable_omr_ocr = config.enable_omr_ocr

        report_progress(progress_callback, "pipeline", 5, msg("progress.create"))
        output_dir = config.work_dir / "pipeline" / uuid.uuid4().hex[:12]
        output_dir.mkdir(parents=True, exist_ok=True)
        outputs = self.pipeline.execute(
            input_path,
            output_dir,
            config=config,
            target_key=target_key,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
            instrument_profile=instrument_profile,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            content_scale_percent=content_scale_percent,
            system_gap_percent=system_gap_percent,
            short_note_gap_percent=short_note_gap_percent,
            beat_gap_percent=beat_gap_percent,
            break_beams_at_beat=break_beams_at_beat,
            measures_per_system=measures_per_system,
            layout=layout,
            title=title,
            enable_omr_ocr=enable_omr_ocr,
            progress_callback=progress_callback,
            **({"observer": observer} if observer is not None else {}),
        )
        _require_rendered_pages(outputs.jianpu_svg_paths)

        report_progress(progress_callback, "pipeline", 96, msg("progress.register"))
        musicxml_id = self.uploads.register(outputs.musicxml_path)
        musicxml_text = read_audiveris_musicxml(outputs.musicxml_path)
        omr_file_id = (
            self.uploads.register(outputs.omr_path)
            if outputs.omr_path is not None
            else None
        )
        jianpu_id = self.uploads.register(outputs.jianpu_text_path)
        render_pages = [
            RenderedSvgPage(
                svg_file_id=self.uploads.register(path),
                page_index=index,
                page_width=1240,
                page_height=1754,
                ocr_text=outputs.ocr_text if index == 0 else "",
                render_map_file_id=(
                    self.uploads.register(render_map_path)
                    if index < len(outputs.render_map_paths)
                    and (render_map_path := outputs.render_map_paths[index])
                    else None
                ),
                layout_key=(
                    layout.key
                    if layout is not None
                    else a4_layout_key(
                        content_scale_percent,
                        system_gap_percent,
                        short_note_gap_percent,
                        beat_gap_percent,
                        break_beams_at_beat,
                        measures_per_system,
                    )
                ),
            )
            for index, path in enumerate(outputs.jianpu_svg_paths)
        ]
        jianpu_text = self.file_service.read_text(outputs.jianpu_text_path)
        overlay_svg_file_id = (
            self.uploads.register(outputs.overlay_svg_path)
            if outputs.overlay_svg_path
            else None
        )
        overlay_file_id = (
            self.uploads.register(outputs.overlay_path)
            if outputs.overlay_path
            else None
        )
        source_map_file_id = (
            self.uploads.register(outputs.source_map_path)
            if outputs.source_map_path
            else None
        )
        return PipelineResponse(
            musicxml_file_id=musicxml_id,
            musicxml_text=musicxml_text,
            omr_file_id=omr_file_id,
            jianpu_text=jianpu_text,
            jianpu_file_id=jianpu_id,
            svg_file_id=render_pages[0].svg_file_id,
            render_pages=render_pages,
            ocr_text=outputs.ocr_text,
            overlay_file_id=overlay_file_id,
            source_map_file_id=source_map_file_id,
            overlay_svg_file_id=overlay_svg_file_id,
            text_anchors=outputs.text_anchors or [],
            text_attachments=outputs.text_attachments or [],
            text_hash=outputs.text_hash,
            warnings=outputs.warnings,
            notation_options=MusicXmlNotationOptions(
                target_key=target_key,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
                instrument_profile=instrument_profile,
            ),
        )


def _copy_musicxml_output(path: Path, output_dir: Path, stem: str) -> Path:
    suffix = path.suffix if path.suffix.lower() in _MUSICXML_SUFFIXES else ".musicxml"
    target = output_dir / f"{stem}{suffix}"
    if path.resolve() != target.resolve():
        shutil.copy2(path, target)
    return target


def _find_omr_file(omr_output_dir: Path) -> Path | None:
    try:
        omr_files = sorted(omr_output_dir.rglob("*.omr"))
    except Exception:
        logger.exception("查找 OMR 文件失败: %s", omr_output_dir)
        return None
    return omr_files[0] if omr_files else None


def _visible_ocr_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    return [
        block
        for block in blocks
        if block.text.strip()
        and block.role != "measure_number"
        and (
            block.bbox is not None
            or block.confidence is not None
            or block.role == "title"
            or (
                block.role in {"expression", "other"}
                and parse_ocr_tempo(block.text) is not None
            )
        )
    ]


def _serialize_text_attachments(items: list[SourceTextAttachment]) -> str:
    if not items:
        return ""
    return json.dumps(
        [
            {
                "id": item.id,
                "text": item.text,
                "bbox": (
                    [
                        item.source_bbox.x,
                        item.source_bbox.y,
                        item.source_bbox.x + item.source_bbox.width,
                        item.source_bbox.y + item.source_bbox.height,
                    ]
                    if item.source_bbox is not None
                    else None
                ),
                "role": item.role,
                "fontSize": item.font_size,
                "confidence": item.ocr_confidence,
                "anchor": item.anchor.model_dump(),
            }
            for item in items
        ],
        ensure_ascii=False,
    )


def _load_source_map(path: Path | None) -> SourceMap | None:
    if path is None:
        return None
    try:
        return SourceMap.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _warn_unanchored_source_elements(
    source_map: SourceMap | None,
    anchors: list[TextAnchor],
) -> None:
    if source_map is None:
        return
    missing = find_unanchored_source_ids(
        source_map,
        {anchor.source_id for anchor in anchors},
    )
    for page, source_ids in missing.items():
        if page > 0:
            localized_warning(
                logger,
                "warning.anchor",
                "第 %d 页有 %d 个原谱标记未关联到简谱文本锚点，可在原谱校正模式查看",
                page=page,
                count=len(source_ids),
            )
        else:
            localized_warning(
                logger,
                "warning.anchorUnknown",
                "有 %d 个原谱标记未关联到简谱文本锚点（来源标记缺少页码），可在原谱校正模式查看",
                count=len(source_ids),
            )


def _unmapped_omr_warnings(
    source_map: SourceMap | None,
    anchors: list[TextAnchor],
) -> list[LocalizedMessage]:
    if source_map is None:
        return []

    anchored_ids = {anchor.source_id for anchor in anchors}
    missing_by_page = find_unanchored_source_ids(source_map, anchored_ids)
    elements_by_id = {
        element.source_id: element
        for sheet in source_map.sheets
        for element in sheet.elements
    }
    warnings: list[LocalizedMessage] = []
    for page, source_ids in missing_by_page.items():
        notehead_count = sum(
            elements_by_id.get(source_id) is not None
            and elements_by_id[source_id].shape.startswith("NOTEHEAD")
            for source_id in source_ids
        )
        if notehead_count <= 0:
            continue
        warnings.append(
            msg("warning.unmapped", page=page, count=notehead_count)
            if page > 0
            else msg("warning.unmappedSource", count=notehead_count)
        )
    return warnings


def _source_image_size(path: Path) -> tuple[int, int] | None:
    if not _is_ocr_image(path):
        return None
    try:
        width, height = image_dimensions(path)
    except OSError:
        return None
    return int(width), int(height)


def _rendered_page_paths(rendered_pages) -> list[Path]:
    return [
        Path(page.path) if hasattr(page, "path") else Path(page)
        for page in rendered_pages
    ]


def _require_rendered_pages(paths: list[Path]) -> None:
    if not paths:
        raise RenderError("渲染器未生成任何简谱 SVG 页面")


def _is_ocr_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES


def _is_musicxml_input(path: Path) -> bool:
    return path.suffix.lower() in _MUSICXML_SUFFIXES


def _generate_overlay(overlay_service: OverlayService, omr_dir: Path) -> Path | None:
    try:
        paths = overlay_service.generate_overlay_svgs(omr_dir)
    except Exception:
        logger.exception("生成 OMR SVG 叠加层失败: %s", omr_dir)
        return None
    return paths[0] if paths else None
