from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ..dependencies import get_ai_actions, get_task_actions
from ...exec.ai.actions import AiActions
from ...exec.tasks.actions import TaskActions
from ...models.ai.schemas import (
    AiChatMessagePageResponse,
    AiChatMessageResponse,
    AiChatRequest,
    AiChatResponse,
    AiChatRunResponse,
    AiChatSessionCreateRequest,
    AiChatSessionResponse,
    AiTranscribeRequest,
)
from ...models.tasks.schemas import TaskSubmitResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/transcribe", response_model=TaskSubmitResponse)
async def transcribe_score(
    request: Request,
    req: AiTranscribeRequest,
    actions: AiActions = Depends(get_ai_actions),
    tasks: TaskActions = Depends(get_task_actions),
):
    return actions.submit_transcribe_task(request.app, req, tasks)


@router.get("/chat/sessions", response_model=list[AiChatSessionResponse])
async def list_chat_sessions(actions: AiActions = Depends(get_ai_actions)):
    return await asyncio.to_thread(actions.list_chat_session_responses)


@router.post("/chat/sessions", response_model=AiChatSessionResponse)
async def create_chat_session(
    req: AiChatSessionCreateRequest,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(actions.create_chat_session_response, req.title)


@router.get(
    "/chat/sessions/{session_id}/messages", response_model=list[AiChatMessageResponse]
)
async def get_chat_messages(
    session_id: str,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(actions.get_chat_message_responses, session_id)


@router.get(
    "/chat/sessions/{session_id}/messages/page",
    response_model=AiChatMessagePageResponse,
)
async def get_chat_message_page(
    session_id: str,
    before_id: int | None = None,
    limit: int = 100,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(
        actions.get_chat_message_page_response, session_id, before_id, limit
    )


@router.delete("/chat/sessions/{session_id}")
async def delete_chat_session(
    session_id: str,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(actions.delete_chat_session, session_id)


@router.delete("/chat/sessions")
async def delete_all_chat_sessions(actions: AiActions = Depends(get_ai_actions)):
    return await asyncio.to_thread(actions.delete_all_chat_sessions)


@router.patch("/chat/sessions/{session_id}", response_model=AiChatSessionResponse)
async def rename_chat_session(
    session_id: str,
    req: AiChatSessionCreateRequest,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(
        actions.rename_chat_session_response, session_id, req.title
    )


@router.get("/chat/runs", response_model=list[AiChatRunResponse])
async def list_chat_runs(
    session_id: str | None = None,
    active_only: bool = False,
    actions: AiActions = Depends(get_ai_actions),
):
    return await asyncio.to_thread(
        actions.list_chat_run_responses,
        session_id=session_id,
        active_only=active_only,
    )


@router.get("/chat/runs/{run_id}", response_model=AiChatRunResponse)
async def get_chat_run(run_id: str, actions: AiActions = Depends(get_ai_actions)):
    return await asyncio.to_thread(actions.get_chat_run_response, run_id)


@router.post("/chat/runs/{run_id}/cancel", response_model=AiChatRunResponse)
async def cancel_chat_run(run_id: str, actions: AiActions = Depends(get_ai_actions)):
    return await asyncio.to_thread(actions.cancel_chat_run_response, run_id)


@router.post("/chat", response_model=AiChatResponse)
async def send_chat_message(
    req: AiChatRequest,
    actions: AiActions = Depends(get_ai_actions),
):
    return await actions.send_chat_message_response_async(req)


@router.post("/chat/stream")
async def stream_chat_message(
    req: AiChatRequest,
    actions: AiActions = Depends(get_ai_actions),
):
    return StreamingResponse(
        actions.stream_chat_events(req),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
