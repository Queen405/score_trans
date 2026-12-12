from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from ...models.common.errors import MissingFileError
from ...models.common.messages import msg
from ...models.common.protocols import UploadFileLike
from ...models.convert.schemas import MusicXmlNotationOptions
from ...models.pipeline.schemas import (
    PipelineByFileIdRequest,
    PipelineOptions,
    PipelineResponse,
)
from ...models.render.schemas import RenderedSvgPage
from ...models.tasks.entities import (
    OmrObserver,
    ProgressCallback,
    report_progress,
)
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.recognize.audiveris_service import read_audiveris_musicxml
from ...services.render.options import A4LayoutOptions
from ...services.settings.settings_service import SettingsService
from ..api_key_check import ensure_ocr_api_key_or_raise
from ..tasks.actions import TaskActions
from ..tasks.recognition import RecognitionTrace
from .recognition import (
    FullPipelineAction,
    ScorePipelineOutputs,
    require_rendered_pages,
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

    def save_upload(self, file: UploadFileLike) -> Path:
        file_id = self.uploads.save(file)
        input_path = self.uploads.get_path(file_id)
        if not input_path:
            raise FileNotFoundError("文件保存失败")
        return input_path

    def _registered_input(self, file_id: str) -> Path:
        path = self.uploads.get_path(file_id)
        if not path or not path.exists():
            raise MissingFileError(file_id)
        return path

    def _check_ocr(self, default: bool) -> bool:
        enabled = self.settings.get_bool("enable_omr_ocr", default)
        if enabled:
            ensure_ocr_api_key_or_raise()
        return enabled

    async def submit_pipeline_task_by_file_id(
        self, req: PipelineByFileIdRequest, *, tasks: TaskActions
    ) -> TaskSubmitResponse:
        path = await asyncio.to_thread(self._registered_input, req.file_id)
        enabled = await asyncio.to_thread(self._check_ocr, True)
        return await self._submit(path, req, tasks, enabled)

    async def submit_pipeline_task(
        self, file: UploadFileLike, req: PipelineOptions, *, tasks: TaskActions
    ) -> TaskSubmitResponse:
        enabled = await asyncio.to_thread(self._check_ocr, False)
        path = await asyncio.to_thread(self.save_upload, file)
        return await self._submit(path, req, tasks, enabled)

    async def _submit(
        self, path: Path, req: PipelineOptions, tasks: TaskActions, enabled: bool
    ) -> TaskSubmitResponse:
        task_id = await tasks.create_task()
        trace = None
        if isinstance(req, PipelineByFileIdRequest) and req.history_page_id is not None:
            trace = await asyncio.to_thread(
                RecognitionTrace, task_id, req.history_page_id, req.file_id, "omr"
            )

        def action(progress: ProgressCallback) -> PipelineResponse:
            return self.run_pipeline_from_path(
                path,
                options=req,
                enable_omr_ocr=enabled,
                progress_callback=progress,
                observer=trace.observe if trace is not None else None,
            )

        await tasks.schedule_omr(
            task_id, action, self.settings.omr_max_parallel_pages, trace
        )
        return TaskSubmitResponse(task_id=task_id)

    def run_pipeline_from_path(
        self,
        input_path: str | Path,
        *,
        options: PipelineOptions | None = None,
        enable_omr_ocr: bool | None = None,
        progress_callback: ProgressCallback | None = None,
        observer: OmrObserver | None = None,
    ) -> PipelineResponse:
        req = options or PipelineOptions()
        config = self.settings.load()
        layout = A4LayoutOptions.from_request(req)
        if enable_omr_ocr is None:
            enable_omr_ocr = config.enable_omr_ocr

        report_progress(progress_callback, "pipeline", 5, msg("progress.create"))
        output_dir = config.work_dir / "pipeline" / uuid.uuid4().hex[:12]
        output_dir.mkdir(parents=True, exist_ok=True)
        outputs = self.pipeline.execute(
            input_path,
            output_dir,
            config=config,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            polyphony_mode=req.polyphony_mode,
            instrument_profile=req.instrument_profile,
            measure_number_mode=req.measure_number_mode,
            layout=layout,
            title=req.title,
            enable_omr_ocr=enable_omr_ocr,
            progress_callback=progress_callback,
            **({"observer": observer} if observer is not None else {}),
        )

        require_rendered_pages(outputs.pages)
        report_progress(progress_callback, "pipeline", 96, msg("progress.register"))
        return self._register_outputs(outputs, layout, req)

    def _optional_file(self, path: Path | None) -> str | None:
        return self.uploads.register(path) if path else None

    def _register_pages(
        self, outputs: ScorePipelineOutputs, layout: A4LayoutOptions
    ) -> list[RenderedSvgPage]:
        return [
            RenderedSvgPage(
                svg_file_id=self.uploads.register(page.path),
                page_index=index,
                page_width=1240,
                page_height=1754,
                ocr_text=outputs.ocr_text if index == 0 else "",
                # 映射随页面注册。某一页没有映射时，后续页的页码保持不变。
                render_map_file_id=self._optional_file(page.render_map_path),
                layout_key=layout.key,
            )
            for index, page in enumerate(outputs.pages)
        ]

    def _register_outputs(
        self,
        outputs: ScorePipelineOutputs,
        layout: A4LayoutOptions,
        options: PipelineOptions,
    ) -> PipelineResponse:
        musicxml_id = self.uploads.register(outputs.musicxml_path)
        musicxml_text = read_audiveris_musicxml(outputs.musicxml_path)
        omr_file_id = self._optional_file(outputs.omr_path)
        jianpu_id = self.uploads.register(outputs.jianpu_text_path)
        render_pages = self._register_pages(outputs, layout)
        jianpu_text = self.file_service.read_text(outputs.jianpu_text_path)

        overlay_svg_file_id = self._optional_file(outputs.overlay_svg_path)
        overlay_file_id = self._optional_file(outputs.overlay_path)
        source_map_file_id = self._optional_file(outputs.source_map_path)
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
            notation_options=MusicXmlNotationOptions.model_validate(
                options, from_attributes=True
            ),
        )
