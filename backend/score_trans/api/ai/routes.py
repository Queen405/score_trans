from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ..streams import chat_frames
from ..dependencies import get_ai_actions, get_task_actions
from ...exec.ai.actions import AiActions
from ...exec.tasks.actions import TaskActions
from ...models.ai.schemas import (
    AiChatMessageResponse,
    AiChatRequest,
    AiChatSessionCreateRequest,
    AiChatSessionResponse,
    AiTranscribeRequest,
    ReviewSubmission,
)
from ...models.tasks.schemas import TaskSubmitResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/transcribe", response_model=TaskSubmitResponse)
async def transcribe_score(
    req: AiTranscribeRequest,
    actions: AiActions = Depends(get_ai_actions),
    tasks: TaskActions = Depends(get_task_actions),
) -> TaskSubmitResponse:
    return await actions.submit_transcribe_task(req, tasks)


@router.post("/review-tasks", response_model=list[TaskSubmitResponse])
async def submit_review(
    req: ReviewSubmission,
    actions: AiActions = Depends(get_ai_actions),
    tasks: TaskActions = Depends(get_task_actions),
) -> list[TaskSubmitResponse]:
    return await actions.submit_review(req, tasks)


@router.delete("/review-tasks/{run_id}")
async def cancel_review(
    run_id: str, tasks: TaskActions = Depends(get_task_actions)
) -> bool:
    return await tasks.reviews.stop(run_id)


@router.get("/chat/sessions", response_model=list[AiChatSessionResponse])
async def list_chat_sessions(
    actions: AiActions = Depends(get_ai_actions),
) -> list[AiChatSessionResponse]:
    return await asyncio.to_thread(actions.list_chat_session_responses)


@router.post("/chat/sessions", response_model=AiChatSessionResponse)
async def create_chat_session(
    req: AiChatSessionCreateRequest,
    actions: AiActions = Depends(get_ai_actions),
) -> AiChatSessionResponse:
    return await asyncio.to_thread(actions.create_chat_session_response, req.title)


@router.get(
    "/chat/sessions/{session_id}/messages", response_model=list[AiChatMessageResponse]
)
async def get_chat_messages(
    session_id: str,
    actions: AiActions = Depends(get_ai_actions),
) -> list[AiChatMessageResponse]:
    return await asyncio.to_thread(actions.get_chat_message_responses, session_id)


@router.delete("/chat/sessions/{session_id}")
async def delete_chat_session(
    session_id: str,
    actions: AiActions = Depends(get_ai_actions),
) -> dict[str, bool]:
    return await asyncio.to_thread(actions.delete_chat_session, session_id)


@router.post("/chat/stream")
async def stream_chat_message(
    req: AiChatRequest,
    actions: AiActions = Depends(get_ai_actions),
) -> StreamingResponse:
    return StreamingResponse(
        chat_frames(actions.stream_chat_events(req)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
