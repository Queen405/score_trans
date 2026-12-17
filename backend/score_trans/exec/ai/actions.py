from __future__ import annotations

import asyncio
from collections.abc import Iterator

from ...models.ai.entities import AiChatMessage, AiChatSession
from ...models.ai.schemas import (
    AiChatMessageResponse,
    AiChatRequest,
    AiChatSessionResponse,
    AiMeasureReviewRequest,
    AiMeasureReviewResponse,
    ReviewSubmission,
)
from ...models.common.errors import MissingFileError, UserInputError
from ...models.common.messages import msg, technical
from ...models.tasks.schemas import TaskSubmitResponse
from ...services.ai.measure_review import review_score_measure
from ...services.ai.review_provider import create_review_provider
from ...services.ai.core.protocols import VisionJianpuProvider
from ...services.ai.chat_service import AiChatService
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.settings.settings_service import SettingsService
from ..tasks.actions import TaskActions


class AiActions:
    def __init__(
        self,
        settings: SettingsService | None = None,
        review_provider: VisionJianpuProvider | None = None,
        chat: AiChatService | None = None,
        uploads: UploadService | None = None,
        file_service: FileService | None = None,
    ) -> None:
        self.settings = settings or SettingsService()
        self.review_provider = review_provider
        self.chat = chat
        self.uploads = uploads or UploadService()
        self.file_service = file_service or FileService()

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
                req,
                self.review_measure,
                thinking=thinking,
                effort=settings.review_effort(),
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
        provider = self.review_provider or create_review_provider()
        return review_score_measure(req, xml, provider)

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
