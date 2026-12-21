from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from ...models.common.messages import LocalizedMessage, msg
from ...models.common.protocols import UploadFileLike
from ...models.recognize.schemas import RecognizeResponse
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import OmrObserver, ProgressCallback, report_progress
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.engines.dispatch import recognize
from ...services.files.upload_service import UploadService
from ...services.overlay.overlay_service import OverlayService
from ...services.recognize.audiveris_service import (
    AudiverisService,
    read_audiveris_musicxml,
)
from ...services.settings.settings_service import SettingsService
from ...utils.warnings import collect_warnings
from ..tasks.actions import TaskActions

logger = logging.getLogger(__name__)


class RecognizeScoreAction:
    def __init__(self, audiveris_service: AudiverisService | None = None) -> None:
        self.audiveris_service = audiveris_service or AudiverisService()

    def execute(
        self,
        input_file: str | Path,
        output_dir: str | Path,
        config: ToolConfig,
        *,
        progress_callback: ProgressCallback | None = None,
        observer: OmrObserver | None = None,
    ) -> Path:
        report_progress(progress_callback, "omr", 15, msg("progress.omrStart"))
        options = {"observer": observer} if observer is not None else {}
        result = recognize(
            self.audiveris_service, input_file, output_dir, config, **options
        )
        report_progress(progress_callback, "omr", 85, msg("progress.omrOutput"))
        return result


class RecognizeActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        settings: SettingsService | None = None,
        recognizer: RecognizeScoreAction | None = None,
        overlay_service: OverlayService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.settings = settings or SettingsService()
        self.recognizer = recognizer or RecognizeScoreAction()
        self.overlay_service = overlay_service or OverlayService()

    def recognize(
        self,
        file: UploadFileLike,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RecognizeResponse:
        input_path = self.save_upload(file)
        return self.recognize_from_path(
            input_path,
            progress_callback=progress_callback,
        )

    def save_upload(self, file: UploadFileLike) -> Path:
        file_id = self.uploads.save(file)
        input_path = self.uploads.get_path(file_id)
        if not input_path:
            raise FileNotFoundError("文件保存失败")
        return input_path

    async def submit_recognize_task(
        self,
        file: UploadFileLike,
        *,
        tasks: TaskActions,
    ) -> TaskSubmitResponse:
        input_path = await asyncio.to_thread(self.save_upload, file)
        task_id = await tasks.create_task()

        def action(progress: ProgressCallback) -> RecognizeResponse:
            return self.recognize_from_path(
                input_path,
                progress_callback=progress,
            )

        await tasks.schedule_omr(task_id, action, self.settings.omr_max_parallel_pages)
        return TaskSubmitResponse(task_id=task_id)

    def recognize_from_path(
        self,
        input_path: str | Path,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RecognizeResponse:
        config = self.settings.load()
        omr_dir = config.work_dir / "audiveris" / uuid.uuid4().hex

        report_progress(progress_callback, "recognize", 5, msg("progress.prepare"))
        with collect_warnings() as warnings:
            musicxml_path = self.recognizer.execute(
                input_path,
                omr_dir,
                config,
                progress_callback=progress_callback,
            )
        report_progress(progress_callback, "recognize", 92, msg("progress.registerXml"))
        return self._register_recognition(omr_dir, musicxml_path, warnings)

    def _register_recognition(
        self, omr_dir: Path, musicxml_path: Path, warnings: list[LocalizedMessage]
    ) -> RecognizeResponse:
        musicxml_id = self.uploads.register(musicxml_path)
        musicxml_text = read_audiveris_musicxml(musicxml_path)
        native_finder = getattr(self.overlay_service, "find_native_overlay", None)
        overlay_path, source_map_path = (
            native_finder(omr_dir) if callable(native_finder) else (None, None)
        )
        overlay_svg_file_id = (
            _generate_overlay_file_id(self.overlay_service, self.uploads, omr_dir)
            if overlay_path is None
            else None
        )
        omr_file_id = _register_omr_file(self.uploads, omr_dir)
        return RecognizeResponse(
            warnings=warnings,
            musicxml_file_id=musicxml_id,
            musicxml_filename=musicxml_path.name,
            musicxml_text=musicxml_text,
            omr_file_id=omr_file_id,
            overlay_file_id=(
                self.uploads.register(overlay_path) if overlay_path else None
            ),
            source_map_file_id=(
                self.uploads.register(source_map_path) if source_map_path else None
            ),
            overlay_svg_file_id=overlay_svg_file_id,
        )


def _generate_overlay_file_id(
    overlay_service: OverlayService,
    uploads: UploadService,
    omr_dir: Path,
) -> str | None:
    try:
        paths = overlay_service.generate_overlay_svgs(omr_dir)
    except Exception:
        logger.exception("生成 Audiveris SVG 叠加层失败: %s", omr_dir)
        return None
    if not paths:
        return None
    return uploads.register(paths[0])


def _register_omr_file(uploads: UploadService, omr_dir: Path) -> str | None:
    try:
        omr_files = sorted(omr_dir.rglob("*.omr"))
    except Exception:
        logger.exception("查找 Audiveris OMR 文件失败: %s", omr_dir)
        return None
    if not omr_files:
        return None
    return uploads.register(omr_files[0])
