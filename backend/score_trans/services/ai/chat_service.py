from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

from ...config.settings import ASSISTANT_API_KEY, ASSISTANT_PROVIDER
from ...dao.ai.chat_dao import AiChatDao
from ...dao.settings.settings_dao import SettingsDao
from ...models.ai.entities import AiChatMessage, AiChatSession
from ...models.common.errors import AITranscriptionError
from ..settings.api_keys import provider_api_key
from ..settings.defaults import configured_settings_dao
from ..settings.provider_profiles import (
    provider_endpoint,
    resolve_provider_profile_or_default,
)
from .core.prompts import build_jianpu_assistant_system_prompt
from .core.protocols import ChatProvider
from .core.registry import create_chat_provider
from .reasoning import answer_only_chunks
from .syntax_context import prepare_question, reply_validation_note

MEMORY_ROUNDS = 20
MAX_CONTEXT_MESSAGES = MEMORY_ROUNDS * 2


class AiChatService:
    def __init__(
        self,
        dao: AiChatDao | None = None,
        settings: SettingsDao | None = None,
        provider: ChatProvider | None = None,
    ) -> None:
        self.dao = dao or AiChatDao()
        self.settings = settings or configured_settings_dao()
        self.provider = provider or self._create_provider()

    def list_sessions(self) -> list[AiChatSession]:
        return self.dao.list_sessions()

    def create_session(self, title: str | None = None) -> AiChatSession:
        return self.dao.create_session(uuid.uuid4().hex, title or "新对话")

    def get_messages(self, session_id: str) -> list[AiChatMessage]:
        if not self.dao.get_session(session_id):
            raise FileNotFoundError(f"AI 会话不存在：{session_id}")
        return self.dao.list_messages(session_id)

    def delete_session(self, session_id: str) -> bool:
        return self.dao.delete_session(session_id)

    def send_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        workspace_page_number: int | None = None,
        enable_thinking: bool | None = None,
    ) -> tuple[str, AiChatMessage, list[AiChatMessage]]:
        clean_message = message.strip()
        if not clean_message:
            raise ValueError("消息不能为空")

        session = self._ensure_session(session_id)
        assistant_text = self._call_model(
            session.id,
            current_user_message=clean_message,
            jianpu_text=jianpu_text,
            workspace_page_number=workspace_page_number,
            enable_thinking=enable_thinking,
        )
        if enable_thinking is False:
            assistant_text = "".join(answer_only_chunks([assistant_text]))
            _require_answer(assistant_text)
        assistant_text += reply_validation_note(assistant_text)
        _, assistant_msg = self.dao.add_exchange(
            session.id,
            user_content=clean_message,
            assistant_content=assistant_text,
            title_if_empty=_title_from_message(clean_message),
        )
        return session.id, assistant_msg, self.dao.list_messages(session.id)

    def stream_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        workspace_page_number: int | None = None,
        enable_thinking: bool | None = None,
    ) -> Iterator[tuple[str, str | AiChatMessage | list[AiChatMessage]]]:
        clean_message = message.strip()
        if not clean_message:
            raise ValueError("消息不能为空")

        session = self._ensure_session(session_id)
        yield "session", session.id
        output = self._stream_model(
            session.id,
            current_user_message=clean_message,
            jianpu_text=jianpu_text,
            workspace_page_number=workspace_page_number,
            enable_thinking=enable_thinking,
        )
        if enable_thinking is False:
            output = answer_only_chunks(output)
        chunks: list[str] = []
        for chunk in output:
            chunks.append(chunk)
            yield "delta", chunk

        assistant_text = "".join(chunks)
        if enable_thinking is False:
            _require_answer(assistant_text)
        note = reply_validation_note(assistant_text)
        if note:
            yield "delta", note
        _, assistant_msg = self.dao.add_exchange(
            session.id,
            user_content=clean_message,
            assistant_content=assistant_text + note,
            title_if_empty=_title_from_message(clean_message),
        )
        yield "message", assistant_msg
        yield "messages", self.dao.list_messages(session.id)

    def _ensure_session(self, session_id: str | None) -> AiChatSession:
        if session_id:
            session = self.dao.get_session(session_id)
            if session:
                return session
        return self.create_session()

    def _create_provider(self) -> ChatProvider:
        settings = self.settings.get_all()
        profile = resolve_provider_profile_or_default(
            "assistant",
            settings.get("assistant_provider"),
        )
        base_url, model = provider_endpoint(settings, "assistant", profile)
        api_key = provider_api_key(settings, "assistant", profile.id)
        if not api_key and profile.id == ASSISTANT_PROVIDER:
            api_key = ASSISTANT_API_KEY
        return create_chat_provider(
            profile.provider,
            base_url=base_url,
            model=model,
            api_key=api_key,
        )

    def _call_model(
        self,
        session_id: str,
        *,
        current_user_message: str,
        jianpu_text: str | None,
        workspace_page_number: int | None,
        enable_thinking: bool | None,
    ) -> str:
        messages = self._build_messages(
            session_id,
            current_user_message=current_user_message,
            jianpu_text=jianpu_text,
            workspace_page_number=workspace_page_number,
        )
        try:
            return self.provider.chat(messages, enable_thinking=enable_thinking)
        except AITranscriptionError:
            raise
        except Exception as exc:
            raise AITranscriptionError(f"工作台 AI 请求失败：{exc}") from exc

    def _stream_model(
        self,
        session_id: str,
        *,
        current_user_message: str,
        jianpu_text: str | None,
        workspace_page_number: int | None,
        enable_thinking: bool | None,
    ) -> Iterator[str]:
        messages = self._build_messages(
            session_id,
            current_user_message=current_user_message,
            jianpu_text=jianpu_text,
            workspace_page_number=workspace_page_number,
        )
        try:
            yield from self.provider.stream_chat(
                messages, enable_thinking=enable_thinking
            )
        except AITranscriptionError:
            raise
        except Exception as exc:
            raise AITranscriptionError(f"工作台 AI 请求失败：{exc}") from exc

    def _build_messages(
        self,
        session_id: str,
        *,
        current_user_message: str,
        jianpu_text: str | None,
        workspace_page_number: int | None,
    ) -> list[dict[str, Any]]:
        content = prepare_question(
            current_user_message, jianpu_text, workspace_page_number
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_jianpu_assistant_system_prompt(content)}
        ]
        history_limit = max(0, MAX_CONTEXT_MESSAGES - 1)
        for memory in self.dao.recent_messages(session_id, history_limit):
            messages.append({"role": memory.role, "content": memory.content})
        messages.append({"role": "user", "content": content})
        return messages


def _title_from_message(message: str) -> str:
    compact = " ".join(message.split())
    if not compact:
        return "新对话"
    return compact[:18] + ("..." if len(compact) > 18 else "")


def _require_answer(content: str) -> None:
    if not content.strip():
        raise AITranscriptionError("模型未返回正文，请重试。")
