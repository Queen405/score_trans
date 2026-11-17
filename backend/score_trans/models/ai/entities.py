from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class AiChatSession:
    id: str
    title: str
    created_at: str
    updated_at: str


@dataclass(slots=True)
class AiChatMessage:
    id: int
    session_id: str
    role: str
    content: str
    created_at: str
    run_id: str | None = None


@dataclass(slots=True)
class AiChatRun:
    id: str
    session_id: str
    client_request_id: str
    status: str
    user_content: str
    assistant_content: str
    error: str | None
    provider: str
    model: str
    owner_id: str
    assistant_message_id: int | None
    created_at: str
    updated_at: str
    completed_at: str | None
    context_json: str | None
    context_truncated: bool
    duration_ms: int
    usage_json: str | None
    repair_count: int
    validation_error_count: int
