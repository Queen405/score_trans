from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

from ...dao.ai.chat_dao import AiChatDao
from ...dao.settings.settings_dao import SettingsDao
from ...models.ai.entities import AiChatMessage, AiChatRun, AiChatSession
from ...models.ai.schemas import AiWorkbenchContext
from ...models.common.errors import AITranscriptionError
from ..settings.api_keys import provider_api_key
from ..settings.defaults import configured_settings_dao
from ..settings.provider_profiles import resolve_provider_profile_or_default
from .core.prompts import build_jianpu_assistant_system_prompt
from .core.protocols import ChatProvider
from .core.registry import create_chat_provider
from .edit_review import repair_instruction, review_assistant_edit
from .workbench_context import (
    MAX_WORKBENCH_CONTEXT_TOKENS,
    build_workbench_context,
    estimate_tokens,
)

MEMORY_ROUNDS = 20
MAX_CONTEXT_MESSAGES = MEMORY_ROUNDS * 2
MAX_JIANPU_CONTEXT_CHARS = 12000
RUN_CONTENT_CHECKPOINT_SECONDS = 0.25
MAX_EDIT_REPAIR_ROUNDS = 2
_PROCESS_OWNER_ID = uuid.uuid4().hex
_ACTIVE_RUNS: set[str] = set()
_SESSION_RUNS: dict[str, str] = {}
_ACTIVE_RUNS_LOCK = threading.Lock()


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

    def get_message_page(
        self,
        session_id: str,
        *,
        before_id: int | None = None,
        limit: int = 100,
    ) -> tuple[list[AiChatMessage], bool]:
        if not self.dao.get_session(session_id):
            raise FileNotFoundError(f"AI 会话不存在：{session_id}")
        return self.dao.list_messages_page(session_id, before_id=before_id, limit=limit)

    def rename_session(self, session_id: str, title: str) -> AiChatSession:
        session = self.dao.get_session(session_id)
        if not session:
            raise FileNotFoundError(f"AI 会话不存在：{session_id}")
        if not title.strip():
            raise ValueError("会话标题不能为空")
        self.dao.update_session_title(session_id, title)
        return self.dao.get_session(session_id) or session

    def delete_all_sessions(self) -> int:
        if self.list_runs(active_only=True):
            raise ValueError("仍有 AI 生成任务，请先停止后再清空会话")
        return self.dao.delete_all_sessions()

    def delete_session(self, session_id: str) -> bool:
        return self.dao.delete_session(session_id)

    def send_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        enable_thinking: bool | None = None,
        client_request_id: str | None = None,
        context: AiWorkbenchContext | None = None,
    ) -> tuple[str, AiChatMessage, list[AiChatMessage], AiChatRun]:
        clean_message = _clean_message(message)
        session, run, is_new = self._prepare_run(
            clean_message,
            session_id=session_id,
            client_request_id=client_request_id,
            jianpu_text=jianpu_text,
            context=context,
        )
        if not is_new:
            if run.status in {"streaming", "cancel_requested"}:
                raise ValueError(f"AI 生成任务仍在进行：{run.id}")
            if run.status in {"failed", "interrupted"}:
                raise AITranscriptionError(run.error or "上一轮 AI 请求未完成")
            messages = self.dao.list_messages(session.id)
            assistant = (
                self.dao.get_message(run.assistant_message_id)
                if run.assistant_message_id is not None
                else None
            )
            if not assistant:
                raise AITranscriptionError(run.error or "上一轮 AI 请求没有回答")
            return session.id, assistant, messages, run

        started = time.monotonic()
        usage_total: dict[str, int] = {}
        try:
            assistant_text = self._call_model(
                session.id,
                current_user_message=clean_message,
                run=run,
                enable_thinking=enable_thinking,
            )
            _merge_provider_usage(usage_total, self.provider)
            repair_count = 0
            repair_errors = []
            validation_error_count = 0
            while True:
                review = review_assistant_edit(assistant_text, run)
                if review:
                    validation_error_count = len(review.errors)
                repair_errors = _errors_requiring_repair(review, run) if review else []
                current = self.dao.get_run(run.id)
                if (
                    not review
                    or not repair_errors
                    or repair_count >= MAX_EDIT_REPAIR_ROUNDS
                    or (current and current.status == "cancel_requested")
                ):
                    break
                repair_count += 1
                assistant_text = self._call_repair_model(
                    session.id,
                    current_user_message=clean_message,
                    run=run,
                    assistant_text=assistant_text,
                    review=review,
                    errors_to_repair=repair_errors,
                )
                _merge_provider_usage(usage_total, self.provider)
            current = self.dao.get_run(run.id)
            cancelled = current and current.status == "cancel_requested"
            if not cancelled and not assistant_text.strip():
                raise AITranscriptionError("工作台 AI 未返回内容，请重试。")
            final, assistant_msg, messages = self.dao.finish_run(
                run.id,
                status="cancelled" if cancelled else "completed",
                assistant_content=assistant_text,
                repair_count=repair_count,
                validation_error_count=validation_error_count,
                **self._run_metrics(started, usage_total),
            )
            if not assistant_msg:
                raise AITranscriptionError("工作台 AI 未返回内容，请重试。")
            return (
                session.id,
                assistant_msg,
                self.dao.recent_messages(session.id, 100),
                final,
            )
        except Exception as exc:
            self._fail_run(run.id, str(exc), started=started)
            raise
        finally:
            self._release_run(run.id)

    def stream_message(
        self,
        message: str,
        *,
        session_id: str | None = None,
        jianpu_text: str | None = None,
        enable_thinking: bool | None = None,
        client_request_id: str | None = None,
        context: AiWorkbenchContext | None = None,
    ) -> Iterator[tuple[str, str | AiChatMessage | AiChatRun | list[AiChatMessage]]]:
        clean_message = _clean_message(message)
        session, run, is_new = self._prepare_run(
            clean_message,
            session_id=session_id,
            client_request_id=client_request_id,
            jianpu_text=jianpu_text,
            context=context,
        )
        try:
            yield "run", run
            yield "session", session.id
            if not is_new:
                if run.status in {"streaming", "cancel_requested"}:
                    yield "active", run
                    return
                if run.status in {"failed", "interrupted"}:
                    yield "run_error", run
                    return
                messages = self.dao.list_messages(session.id)
                assistant = (
                    self.dao.get_message(run.assistant_message_id)
                    if run.assistant_message_id is not None
                    else None
                )
                if assistant:
                    yield "message", assistant
                yield "messages", messages
                return

            chunks: list[str] = []
            started = time.monotonic()
            usage_total: dict[str, int] = {}
            last_checkpoint = started
            try:
                repair_count = 0
                repair_errors = []
                validation_error_count = 0
                repair_review = None
                while True:
                    current = self.dao.get_run(run.id)
                    if current and current.status == "cancel_requested":
                        break
                    chunks_for_round = (
                        self._stream_model(
                            session.id,
                            current_user_message=clean_message,
                            run=run,
                            enable_thinking=enable_thinking,
                        )
                        if repair_review is None
                        else self._stream_repair_model(
                            session.id,
                            current_user_message=clean_message,
                            run=run,
                            assistant_text=repair_review.source_text,
                            review=repair_review,
                            errors_to_repair=repair_errors,
                        )
                    )
                    for chunk in chunks_for_round:
                        current = self.dao.get_run(run.id)
                        if current and current.status == "cancel_requested":
                            break
                        chunks.append(chunk)
                        content = "".join(chunks)
                        now = time.monotonic()
                        if now - last_checkpoint >= RUN_CONTENT_CHECKPOINT_SECONDS:
                            self.dao.update_run_content(run.id, content)
                            last_checkpoint = now
                        yield "delta", chunk

                    _merge_provider_usage(usage_total, self.provider)
                    content = "".join(chunks)
                    current = self.dao.get_run(run.id)
                    if current and current.status == "cancel_requested":
                        break
                    if not content.strip():
                        raise AITranscriptionError("工作台 AI 未返回内容，请重试。")
                    review = review_assistant_edit(content, run)
                    repair_errors = _errors_requiring_repair(review, run) if review else []
                    if review:
                        validation_error_count = len(review.errors)
                    elif repair_review is not None:
                        # A repair can abandon the edit block and return only an
                        # explanation. Keep the last real error count instead of
                        # presenting that missing proposal as a clean result.
                        validation_error_count = len(repair_review.errors)
                    if (
                        not review
                        or not repair_errors
                        or repair_count >= MAX_EDIT_REPAIR_ROUNDS
                    ):
                        break
                    repair_count += 1
                    yield (
                        "status",
                        {
                            "phase": "repairing",
                            "round": repair_count,
                            "error_count": validation_error_count,
                        },
                    )
                    yield "replace", ""
                    chunks = []
                    self.dao.update_run_content(run.id, "")
                    review.source_text = content
                    repair_review = review
                    last_checkpoint = time.monotonic()

                current = self.dao.get_run(run.id)
                cancelled = current and current.status == "cancel_requested"
                if not cancelled and not content.strip():
                    raise AITranscriptionError("工作台 AI 未返回内容，请重试。")
                final, assistant_msg, messages = self.dao.finish_run(
                    run.id,
                    status="cancelled" if cancelled else "completed",
                    assistant_content=content,
                    repair_count=repair_count,
                    validation_error_count=validation_error_count,
                    **self._run_metrics(started, usage_total),
                )
                yield "run", final
                if assistant_msg:
                    yield "message", assistant_msg
                yield "messages", self.dao.recent_messages(session.id, 100)
            except GeneratorExit:
                current = self.dao.get_run(run.id)
                status = (
                    "cancelled"
                    if current and current.status == "cancel_requested"
                    else "interrupted"
                )
                self.dao.finish_run(
                    run.id,
                    status=status,
                    assistant_content="".join(chunks),
                    error=None if status == "cancelled" else "连接中断",
                    **self._run_metrics(started, usage_total),
                )
                raise
            except Exception as exc:
                current = self.dao.get_run(run.id)
                if current and current.status == "cancel_requested":
                    final, assistant_msg, messages = self.dao.finish_run(
                        run.id,
                        status="cancelled",
                        assistant_content="".join(chunks),
                        **self._run_metrics(started, usage_total),
                    )
                    yield "run", final
                    if assistant_msg:
                        yield "message", assistant_msg
                    yield "messages", self.dao.recent_messages(session.id, 100)
                    return
                self._fail_run(run.id, str(exc), "".join(chunks), started=started)
                raise

        finally:
            if is_new:
                self._release_run(run.id)

    def get_run(self, run_id: str) -> AiChatRun:
        run = self.dao.get_run(run_id)
        if not run:
            raise FileNotFoundError(f"AI 生成任务不存在：{run_id}")
        return self._recover_stale_run(run)

    def list_runs(
        self, *, session_id: str | None = None, active_only: bool = False
    ) -> list[AiChatRun]:
        runs = [
            self._recover_stale_run(run)
            for run in self.dao.list_runs(
                session_id=session_id, active_only=active_only
            )
        ]
        if active_only:
            return [
                run for run in runs if run.status in {"streaming", "cancel_requested"}
            ]
        return runs

    def cancel_run(self, run_id: str) -> AiChatRun:
        run = self.get_run(run_id)
        if run.status not in {"streaming", "cancel_requested"}:
            return run
        cancelled = self.dao.request_run_cancellation(run_id)
        if not cancelled:
            raise FileNotFoundError(f"AI 生成任务不存在：{run_id}")
        return cancelled

    def _prepare_run(
        self,
        clean_message: str,
        *,
        session_id: str | None,
        client_request_id: str | None,
        jianpu_text: str | None,
        context: AiWorkbenchContext | None,
    ) -> tuple[AiChatSession, AiChatRun, bool]:
        request_id = client_request_id or uuid.uuid4().hex
        existing = self.dao.get_run_by_client_request(request_id)
        if existing:
            session = self.dao.get_session(existing.session_id)
            if not session:
                raise FileNotFoundError(f"AI 会话不存在：{existing.session_id}")
            return session, self._recover_stale_run(existing), False

        session, _ = self._ensure_session(session_id)
        workbench = context or AiWorkbenchContext(jianpu_text=jianpu_text or "")
        run = self.dao.create_run(
            uuid.uuid4().hex,
            session.id,
            client_request_id=request_id,
            user_content=clean_message,
            provider=self.provider.__class__.__name__,
            model=str(getattr(self.provider, "model", "")),
            owner_id=_PROCESS_OWNER_ID,
            title_if_empty=_title_from_message(clean_message),
            context_json=workbench.model_dump_json(),
        )
        with _ACTIVE_RUNS_LOCK:
            active_session_run = _SESSION_RUNS.get(session.id)
            if active_session_run:
                self.dao.finish_run(
                    run.id,
                    status="failed",
                    assistant_content="",
                    error="同一会话已有生成任务",
                )
                raise ValueError("同一会话已有生成任务，请等待完成后再发送")
            _ACTIVE_RUNS.add(run.id)
            _SESSION_RUNS[session.id] = run.id
        return session, run, True

    def _recover_stale_run(self, run: AiChatRun) -> AiChatRun:
        if run.status not in {"streaming", "cancel_requested"}:
            return run
        with _ACTIVE_RUNS_LOCK:
            active = run.id in _ACTIVE_RUNS
        if active and run.owner_id == _PROCESS_OWNER_ID:
            return run
        recovered, _, _ = self.dao.finish_run(
            run.id,
            status="interrupted",
            assistant_content=run.assistant_content,
            error="生成过程被中断，请重新发送",
        )
        return recovered

    def _fail_run(
        self,
        run_id: str,
        error: str,
        assistant_content: str = "",
        *,
        started: float | None = None,
        usage_total: dict[str, int] | None = None,
    ) -> None:
        run = self.dao.get_run(run_id)
        if run and run.status in {"streaming", "cancel_requested"}:
            self.dao.finish_run(
                run_id,
                status="failed",
                assistant_content=assistant_content,
                error=error,
                **(
                    self._run_metrics(started, usage_total)
                    if started is not None
                    else {}
                ),
            )

    def _run_metrics(
        self, started: float, usage: dict[str, int] | None = None
    ) -> dict[str, object]:
        usage = (
            usage if usage is not None else getattr(self.provider, "last_usage", None)
        )
        return {
            "duration_ms": max(0, round((time.monotonic() - started) * 1000)),
            "usage_json": json.dumps(usage) if usage else None,
        }

    @staticmethod
    def _release_run(run_id: str) -> None:
        with _ACTIVE_RUNS_LOCK:
            _ACTIVE_RUNS.discard(run_id)
            for session_id, active_id in list(_SESSION_RUNS.items()):
                if active_id == run_id:
                    _SESSION_RUNS.pop(session_id, None)

    def _ensure_session(self, session_id: str | None) -> tuple[AiChatSession, bool]:
        if session_id:
            session = self.dao.get_session(session_id)
            if not session:
                raise FileNotFoundError(f"AI 会话不存在：{session_id}")
            return session, False
        return self.create_session(), True

    def _create_provider(self) -> ChatProvider:
        settings = self.settings.get_all()
        profile = resolve_provider_profile_or_default(
            "assistant",
            settings.get("assistant_provider"),
        )
        return create_chat_provider(
            profile.provider,
            base_url=settings.get("assistant_base_url") or profile.base_url,
            model=settings.get("assistant_model") or profile.model,
            api_key=provider_api_key(settings, "assistant", profile.id),
        )

    def _call_model(
        self,
        session_id: str,
        *,
        current_user_message: str,
        run: AiChatRun,
        enable_thinking: bool | None,
    ) -> str:
        messages = self._build_messages(
            session_id,
            current_user_message=current_user_message,
            run=run,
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
        run: AiChatRun,
        enable_thinking: bool | None,
    ) -> Iterator[str]:
        messages = self._build_messages(
            session_id,
            current_user_message=current_user_message,
            run=run,
        )
        try:
            yield from self.provider.stream_chat(
                messages, enable_thinking=enable_thinking
            )
        except AITranscriptionError:
            raise
        except Exception as exc:
            raise AITranscriptionError(f"工作台 AI 请求失败：{exc}") from exc

    def _call_repair_model(
        self,
        session_id: str,
        *,
        current_user_message: str,
        run: AiChatRun,
        assistant_text: str,
        review: Any,
        errors_to_repair: Any,
    ) -> str:
        messages = self._repair_messages(
            session_id,
            current_user_message=current_user_message,
            run=run,
            assistant_text=assistant_text,
            review=review,
            errors_to_repair=errors_to_repair,
        )
        return self.provider.chat(messages, enable_thinking=False)

    def _stream_repair_model(
        self,
        session_id: str,
        *,
        current_user_message: str,
        run: AiChatRun,
        assistant_text: str,
        review: Any,
        errors_to_repair: Any,
    ) -> Iterator[str]:
        messages = self._repair_messages(
            session_id,
            current_user_message=current_user_message,
            run=run,
            assistant_text=assistant_text,
            review=review,
            errors_to_repair=errors_to_repair,
        )
        yield from self.provider.stream_chat(messages, enable_thinking=False)

    def _repair_messages(
        self,
        session_id: str,
        *,
        current_user_message: str,
        run: AiChatRun,
        assistant_text: str,
        review: Any,
        errors_to_repair: Any,
    ) -> list[dict[str, Any]]:
        return [
            *self._build_messages(
                session_id,
                current_user_message=current_user_message,
                run=run,
            ),
            {"role": "assistant", "content": assistant_text},
            {
                "role": "user",
                "content": repair_instruction(
                    review, review.scope, errors_to_repair=errors_to_repair
                ),
            },
        ]

    def _build_messages(
        self,
        session_id: str,
        *,
        current_user_message: str,
        run: AiChatRun,
    ) -> list[dict[str, Any]]:
        context = (
            AiWorkbenchContext.model_validate_json(run.context_json)
            if run.context_json
            else AiWorkbenchContext()
        )
        system_content = build_jianpu_assistant_system_prompt(context.locale)
        model_context_tokens = int(getattr(self.provider, "context_tokens", 32768))
        output_tokens = int(getattr(self.provider, "max_tokens", 4096))
        output_reserve = min(output_tokens, model_context_tokens // 2)
        input_budget = max(512, model_context_tokens - output_reserve - 512)
        context_budget = max(
            256,
            min(
                MAX_WORKBENCH_CONTEXT_TOKENS,
                input_budget // 2 - estimate_tokens(current_user_message),
            ),
        )
        context_content, truncated = build_workbench_context(context, context_budget)
        self.dao.set_run_context_truncated(run.id, truncated)

        question_label = "User question" if context.locale == "en-US" else "用户问题"
        content = current_user_message
        if context_content:
            content = (
                context_content
                + chr(10) * 2
                + "---"
                + chr(10)
                + f"【{question_label}】"
                + chr(10)
                + current_user_message
            )

        history_limit = max(0, MAX_CONTEXT_MESSAGES - 1)
        history = self.dao.recent_messages(session_id, history_limit)
        while history:
            total = (
                estimate_tokens(system_content)
                + estimate_tokens(content)
                + sum(estimate_tokens(item.content) for item in history)
            )
            if total <= input_budget:
                break
            history.pop(0)

        return [
            {"role": "system", "content": system_content},
            *[{"role": memory.role, "content": memory.content} for memory in history],
            {"role": "user", "content": content},
        ]


def _errors_requiring_repair(review, run: AiChatRun):
    if not run.context_json:
        return review.introduced_errors
    context = AiWorkbenchContext.model_validate_json(run.context_json)
    return review.errors if context.fix_existing_errors else review.introduced_errors


def _title_from_message(message: str) -> str:
    compact = " ".join(message.split())
    if not compact:
        return "新对话"
    return compact[:18] + ("..." if len(compact) > 18 else "")


def _merge_provider_usage(total: dict[str, int], provider: ChatProvider) -> None:
    usage = getattr(provider, "last_usage", None)
    if not usage:
        return
    for key, value in usage.items():
        total[key] = total.get(key, 0) + value


def _clean_message(message: str) -> str:
    clean_message = message.strip()
    if not clean_message:
        raise ValueError("消息不能为空")
    return clean_message
