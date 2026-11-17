from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from score_trans.config.settings import PDF_RENDER_DPI

from ...models.ai.entities import AiChatMessage, AiChatRun, AiChatSession
from ...models.ai.schemas import (
    AiChatMessagePageResponse,
    AiChatMessageResponse,
    AiChatRequest,
    AiChatResponse,
    AiChatRunResponse,
    AiChatSessionResponse,
    AiWorkbenchContext,
    AiTranscribeRequest,
    AiTranscribeResponse,
    AiTranscribedPage,
)
from ...models.tasks.entities import ProgressCallback, report_progress
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.ai.chat_service import AiChatService
from ...services.ai.transcription import AiTranscriptionService
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.settings.settings_service import SettingsService
from ..api_key_check import ensure_ai_api_key_or_raise
from ..tasks.actions import TaskActions
from ..tasks.background import run_sync_task, schedule_background_task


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
            raise FileNotFoundError(f"文件不存在：{req.file_id}")

        config = self.settings.load()
        output_dir = config.work_dir / "ai_transcribe" / uuid.uuid4().hex[:12]
        report_progress(progress_callback, "ai", 5, "准备 AI 转写")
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

        report_progress(progress_callback, "ai", 88, "写入 AI 草稿")
        jianpu_path = output_dir / f"{source.stem}_ai_jianpu.txt"
        self.file_service.write_text(jianpu_path, result.merged_jianpu_text)
        jianpu_file_id = self.uploads.register(jianpu_path)

        report_progress(progress_callback, "ai", 94, "注册 AI 页面")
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
                    warnings=page.result.warnings,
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

    def submit_transcribe_task(
        self,
        app: Any,
        req: AiTranscribeRequest,
        tasks: TaskActions,
    ) -> TaskSubmitResponse:
        ensure_ai_api_key_or_raise()
        task_id = tasks.create_task()

        def action(progress: ProgressCallback):
            return self.transcribe_score(req, progress_callback=progress)

        schedule_background_task(app, task_id, run_sync_task(task_id, tasks, action))
        return TaskSubmitResponse(task_id=task_id)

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

    def get_chat_message_page_response(
        self, session_id: str, before_id: int | None, limit: int
    ) -> AiChatMessagePageResponse:
        messages, has_more = self._chat().get_message_page(
            session_id, before_id=before_id, limit=limit
        )
        return AiChatMessagePageResponse(
            messages=[_message_response(message) for message in messages],
            has_more=has_more,
        )

    def rename_chat_session_response(
        self, session_id: str, title: str | None
    ) -> AiChatSessionResponse:
        if title is None:
            raise ValueError("会话标题不能为空")
        return _session_response(self._chat().rename_session(session_id, title))

    def delete_all_chat_sessions(self) -> dict[str, int]:
        return {"deleted": self._chat().delete_all_sessions()}

    def delete_chat_session(self, session_id: str) -> dict[str, bool]:
        deleted = self._chat().delete_session(session_id)
        if not deleted:
            raise FileNotFoundError(f"AI 会话不存在：{session_id}")
        return {"ok": True}

    def send_chat_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        enable_thinking: bool | None = None,
        client_request_id: str | None = None,
        context: AiWorkbenchContext | None = None,
    ) -> tuple[str, AiChatMessage, list[AiChatMessage], AiChatRun]:
        return self._chat().send_message(
            message,
            session_id=session_id,
            jianpu_text=jianpu_text,
            enable_thinking=enable_thinking,
            client_request_id=client_request_id,
            context=context,
        )

    def send_chat_message_response(self, req: AiChatRequest) -> AiChatResponse:
        session_id, assistant_message, messages, run = self.send_chat_message(
            req.message,
            session_id=req.session_id,
            jianpu_text=req.jianpu_text,
            enable_thinking=req.enable_thinking,
            client_request_id=req.client_request_id,
            context=req.context,
        )
        return AiChatResponse(
            session_id=session_id,
            message=_message_response(assistant_message),
            messages=[_message_response(message) for message in messages],
            run=_run_response(run),
        )

    async def send_chat_message_response_async(
        self, req: AiChatRequest
    ) -> AiChatResponse:
        return await asyncio.to_thread(self.send_chat_message_response, req)

    def stream_chat_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        enable_thinking: bool | None = None,
        client_request_id: str | None = None,
        context: AiWorkbenchContext | None = None,
    ) -> Iterator[
        tuple[
            str,
            str | AiChatMessage | AiChatRun | list[AiChatMessage] | dict[str, Any],
        ]
    ]:
        return self._chat().stream_message(
            message,
            session_id=session_id,
            jianpu_text=jianpu_text,
            enable_thinking=enable_thinking,
            client_request_id=client_request_id,
            context=context,
        )

    def get_chat_run_response(self, run_id: str) -> AiChatRunResponse:
        return _run_response(self._chat().get_run(run_id))

    def list_chat_run_responses(
        self, *, session_id: str | None = None, active_only: bool = False
    ) -> list[AiChatRunResponse]:
        return [
            _run_response(run)
            for run in self._chat().list_runs(
                session_id=session_id, active_only=active_only
            )
        ]

    def cancel_chat_run_response(self, run_id: str) -> AiChatRunResponse:
        return _run_response(self._chat().cancel_run(run_id))

    def stream_chat_events(self, req: AiChatRequest) -> Iterator[str]:
        final_message: AiChatMessage | None = None
        current_run: AiChatRun | None = None
        session_id = req.session_id or ""
        try:
            for event, payload in self.stream_chat_message(
                req.message,
                session_id=req.session_id,
                jianpu_text=req.jianpu_text,
                enable_thinking=req.enable_thinking,
                client_request_id=req.client_request_id,
                context=req.context,
            ):
                if event == "run" and isinstance(payload, AiChatRun):
                    current_run = payload
                    yield _sse("run", {"run": _run_response(payload).model_dump()})
                elif event == "session":
                    session_id = str(payload)
                    yield _sse("session", {"session_id": payload})
                elif event == "delta":
                    yield _sse("delta", {"content": payload})
                elif event == "replace":
                    yield _sse("replace", {"content": payload})
                elif event == "status" and isinstance(payload, dict):
                    yield _sse("status", payload)
                elif event == "active" and isinstance(payload, AiChatRun):
                    yield _sse(
                        "error",
                        {
                            "error": "该请求仍在生成，请恢复现有任务",
                            "code": "run_active",
                            "run_id": payload.id,
                        },
                    )
                    return
                elif event == "run_error" and isinstance(payload, AiChatRun):
                    yield _sse(
                        "error",
                        {
                            "error": payload.error or "上一轮 AI 请求未完成",
                            "code": "run_failed",
                            "run_id": payload.id,
                        },
                    )
                    return
                elif event == "message" and isinstance(payload, AiChatMessage):
                    final_message = payload
                elif event == "messages" and isinstance(payload, list):
                    yield _sse(
                        "done",
                        {
                            "session_id": session_id,
                            "message": _message_response(final_message).model_dump()
                            if final_message
                            else None,
                            "messages": [
                                _message_response(message).model_dump()
                                for message in payload
                            ],
                            "run": _run_response(current_run).model_dump()
                            if current_run
                            else None,
                        },
                    )
        except Exception as exc:
            yield _sse(
                "error",
                {
                    "error": str(exc),
                    "run_id": current_run.id if current_run else None,
                },
            )

    def _chat(self) -> AiChatService:
        if self.chat is None:
            self.chat = AiChatService()
        return self.chat


def _first_page_title(pages: list[AiTranscribedPage]) -> str | None:
    for page in pages:
        if page.title:
            return page.title
    return None


def _run_response(run: AiChatRun) -> AiChatRunResponse:
    return AiChatRunResponse(
        id=run.id,
        session_id=run.session_id,
        client_request_id=run.client_request_id,
        status=run.status,
        user_content=run.user_content,
        assistant_content=run.assistant_content,
        error=run.error,
        provider=run.provider,
        model=run.model,
        created_at=run.created_at,
        updated_at=run.updated_at,
        completed_at=run.completed_at,
        context=AiWorkbenchContext.model_validate_json(run.context_json)
        if run.context_json
        else None,
        context_truncated=run.context_truncated,
        duration_ms=run.duration_ms,
        usage=json.loads(run.usage_json) if run.usage_json else None,
        repair_count=run.repair_count,
        validation_error_count=run.validation_error_count,
    )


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
        run_id=message.run_id,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"
