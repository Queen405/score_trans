from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from pathlib import Path

from score_trans.config.settings import PDF_RENDER_DPI

from ...models.ai.entities import AiChatMessage, AiChatSession
from ...models.ai.schemas import (
    AiChatMessageResponse,
    AiChatRequest,
    AiChatSessionResponse,
    AiTranscribedPage,
    AiTranscribeRequest,
    AiTranscribeResponse,
    AiMeasureReviewRequest,
    AiMeasureReviewResponse,
    ReviewSubmission,
)
from ...models.common.errors import MissingFileError, UserInputError
from ...models.common.messages import msg, technical
from ...models.tasks.entities import ProgressCallback, report_progress
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.ai.measure_review import review_score_measure
from ...services.ai.chat_service import AiChatService
from ...services.ai.transcription import AiTranscriptionService
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.settings.settings_service import SettingsService
from ..api_key_check import ensure_ai_api_key_or_raise
from ..tasks.actions import TaskActions
from ..tasks.background import run_sync_task
from ..tasks.recognition import RecognitionTrace


class AiActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        settings: SettingsService | None = None,
        transcriber: AiTranscriptionService | None = None,
        chat: AiChatService | None = None,
        file_service: FileService | None = None,
        default_render_dpi: int | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.settings = settings or SettingsService()
        self.transcriber = transcriber or AiTranscriptionService()
        self.chat = chat
        self.file_service = file_service or FileService()
        self.default_render_dpi = (
            default_render_dpi if default_render_dpi is not None else PDF_RENDER_DPI
        )

    def transcribe_score(
        self,
        req: AiTranscribeRequest,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> AiTranscribeResponse:
        source = self.uploads.get_path(req.file_id)
        if not source or not source.exists():
            raise MissingFileError(req.file_id)

        config = self.settings.load()
        output_dir = config.work_dir / "ai_transcribe" / uuid.uuid4().hex[:12]
        report_progress(progress_callback, "ai", 5, msg("progress.aiStart"))
        result = self.transcriber.transcribe(
            source,
            output_dir,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            title=req.title,
            render_dpi=(
                req.render_dpi
                if req.render_dpi is not None
                else self.default_render_dpi
            ),
            max_pages=req.max_pages,
            extra_prompt=req.prompt,
            normalize=req.normalize,
            check_measure_durations=config.jianpu_measure_duration_check,
            progress_callback=progress_callback,
        )

        report_progress(progress_callback, "ai", 88, msg("progress.aiWrite"))
        jianpu_path = output_dir / f"{source.stem}_ai_jianpu.txt"
        self.file_service.write_text(jianpu_path, result.merged_jianpu_text)
        jianpu_file_id = self.uploads.register(jianpu_path)

        report_progress(progress_callback, "ai", 94, msg("progress.aiRegister"))
        pages: list[AiTranscribedPage] = []
        for page in result.pages:
            image_file_id = self._register_page_image(
                req.file_id,
                source,
                page.prepared.image_path,
                page.prepared.generated,
            )
            pages.append(
                AiTranscribedPage(
                    page_index=page.prepared.page_index,
                    page_image_file_id=image_file_id,
                    page_image_filename=page.prepared.image_path.name,
                    title=page.result.title,
                    key=page.result.key,
                    meter=page.result.meter,
                    tempo=page.result.tempo,
                    jianpu_text=page.jianpu_text,
                    warnings=[
                        *page.result.local_warnings,
                        *(
                            technical("warning.provider", w)
                            for w in page.result.warnings
                        ),
                    ],
                    validation_errors=page.validation_errors,
                    confidence=page.result.confidence,
                )
            )

        return AiTranscribeResponse(
            source_file_id=req.file_id,
            source_filename=source.name,
            target_key=req.target_key,
            title=req.title or _first_page_title(pages),
            merged_jianpu_text=result.merged_jianpu_text,
            jianpu_file_id=jianpu_file_id,
            pages=pages,
            warnings=result.warnings,
        )

    async def submit_transcribe_task(
        self,
        req: AiTranscribeRequest,
        tasks: TaskActions,
    ) -> TaskSubmitResponse:
        ensure_ai_api_key_or_raise()
        task_id = await tasks.create_task()
        trace = (
            await asyncio.to_thread(
                RecognitionTrace, task_id, req.history_page_id, req.file_id, "ai"
            )
            if req.history_page_id is not None
            else None
        )

        def action(progress: ProgressCallback) -> AiTranscribeResponse:
            return self.transcribe_score(req, progress_callback=progress)

        tasks.runtime.schedule(
            task_id, run_sync_task(task_id, tasks, action, trace=trace)
        )
        return TaskSubmitResponse(task_id=task_id)

    async def submit_review(
        self, req: ReviewSubmission, tasks: TaskActions
    ) -> list[TaskSubmitResponse]:
        async with tasks.runtime.settings_lock:
            settings = await asyncio.to_thread(self.settings.get_all)
            if not settings.get_bool("ai_review_enabled", True):
                raise UserInputError(msg("issue.reviewDisabled"), "AI review disabled")
            tasks.reviews.set_limit(settings.review_limit())
            thinking = settings.get_bool("ai_review_thinking", True)
            return await tasks.reviews.submit(
                req, self.review_measure, thinking=thinking
            )

    def review_measure(
        self, req: AiMeasureReviewRequest
    ) -> list[AiMeasureReviewResponse]:
        if not self.settings.get_bool("ai_review_enabled", True):
            raise UserInputError(msg("issue.reviewDisabled"), "AI review disabled")
        xml = req.working_musicxml
        if not xml:
            path = self.uploads.get_path(req.musicxml_file_id)
            if not path:
                raise MissingFileError(req.musicxml_file_id)
            xml = self.file_service.read_musicxml_text(path)
        return review_score_measure(req, xml, self.transcriber.provider)

    def _register_page_image(
        self,
        source_file_id: str,
        source_path: Path,
        image_path: Path,
        generated: bool,
    ) -> str:
        if not generated and image_path.resolve() == source_path.resolve():
            return source_file_id
        return self.uploads.register(image_path)

    def list_chat_sessions(self) -> list[AiChatSession]:
        return self._chat().list_sessions()

    def list_chat_session_responses(self) -> list[AiChatSessionResponse]:
        return [_session_response(session) for session in self.list_chat_sessions()]

    def create_chat_session(self, title: str | None = None) -> AiChatSession:
        return self._chat().create_session(title)

    def create_chat_session_response(
        self, title: str | None = None
    ) -> AiChatSessionResponse:
        return _session_response(self.create_chat_session(title))

    def get_chat_messages(self, session_id: str) -> list[AiChatMessage]:
        return self._chat().get_messages(session_id)

    def get_chat_message_responses(
        self, session_id: str
    ) -> list[AiChatMessageResponse]:
        return [
            _message_response(message) for message in self.get_chat_messages(session_id)
        ]

    def delete_chat_session(self, session_id: str) -> dict[str, bool]:
        deleted = self._chat().delete_session(session_id)
        if not deleted:
            raise FileNotFoundError(f"AI 会话不存在：{session_id}")
        return {"ok": True}

    def stream_chat_events(
        self, req: AiChatRequest
    ) -> Iterator[tuple[str, dict[str, object]]]:
        final_message: AiChatMessage | None = None
        try:
            for event, payload in self._chat().stream_message(
                req.message,
                session_id=req.session_id,
                jianpu_text=req.jianpu_text,
                workspace_page_number=req.workspace_page_number,
                enable_thinking=req.enable_thinking,
            ):
                if event == "session":
                    yield ("session", {"session_id": payload})
                elif event == "delta":
                    yield ("delta", {"content": payload})
                elif event == "message" and isinstance(payload, AiChatMessage):
                    final_message = payload
                elif event == "messages" and isinstance(payload, list):
                    yield "done", _completed_chat(final_message, payload)
        except Exception as exc:
            yield (
                "error",
                {
                    "error": technical("issue.ai", str(exc)).model_dump(
                        exclude_none=True
                    )
                },
            )

    def _chat(self) -> AiChatService:
        if self.chat is None:
            self.chat = AiChatService()
        return self.chat


def _completed_chat(
    final: AiChatMessage | None, messages: list[AiChatMessage]
) -> dict[str, object]:
    return {
        "session_id": final.session_id if final else "",
        "message": _message_response(final).model_dump() if final else None,
        "messages": [_message_response(item).model_dump() for item in messages],
    }


def _first_page_title(pages: list[AiTranscribedPage]) -> str | None:
    for page in pages:
        if page.title:
            return page.title
    return None


def _session_response(session: AiChatSession) -> AiChatSessionResponse:
    return AiChatSessionResponse(
        id=session.id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def _message_response(message: AiChatMessage) -> AiChatMessageResponse:
    return AiChatMessageResponse(
        id=message.id,
        session_id=message.session_id,
        role=message.role,
        content=message.content,
        created_at=message.created_at,
    )
