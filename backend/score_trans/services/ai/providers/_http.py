"""Shared httpx-based OpenAI-compatible chat completions client."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from ....models.common.errors import AITranscriptionError
from ....utils.openai_response import (
    completion_content,
    completion_finish_reason,
    stream_delta,
    stream_finish_reason,
)


@dataclass(slots=True)
class CompletionResult:
    """Non-stream completion content plus the provider finish metadata.

    Internal to the AI provider layer: callers that only need text use
    ``result.content``; continuation logic additionally inspects
    ``finish_reason`` ("stop", "length", or None when the provider omits it).
    """

    content: str
    finish_reason: str | None = None
    usage: dict[str, int] | None = None


@dataclass(slots=True)
class StreamChunk:
    """One streamed text piece, or a final marker carrying finish_reason.

    A trailing chunk with empty ``text`` and non-None ``finish_reason`` is
    emitted once per stream so consumers can detect truncation ("length").
    """

    text: str
    finish_reason: str | None = None
    usage: dict[str, int] | None = None


_CLIENT: httpx.Client | None = None
_CLIENT_LOCK = threading.Lock()


def get_ai_http_client() -> httpx.Client:
    global _CLIENT
    if _CLIENT is None:
        with _CLIENT_LOCK:
            if _CLIENT is None:
                _CLIENT = httpx.Client()
    return _CLIENT


def close_ai_http_client() -> None:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is not None:
            _CLIENT.close()
            _CLIENT = None


def _raise_for_status(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = response.status_code
        # ``client.stream()`` responses do not expose ``content``/``json()``
        # until their body is read. Read once before extracting the provider's
        # structured error so ResponseNotRead never hides the actual failure.
        response.read()
        detail = _provider_error_detail(response)
        if status in {401, 403}:
            message = "AI API 认证失败，请检查 API Key"
        elif status == 429:
            message = "AI API 请求受限或额度不足，请稍后重试"
        else:
            message = f"AI API 返回 HTTP {status}"
        raise AITranscriptionError(
            f"{message}{f'：{detail}' if detail else ''}"
        ) from exc


def _provider_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
        error = payload.get("error", {})
        detail = error.get("message", "") if isinstance(error, dict) else str(error)
    except (ValueError, AttributeError):
        detail = ""
    return str(detail)[:500]


def _usage(data: dict[str, Any]) -> dict[str, int] | None:
    raw = data.get("usage")
    if not isinstance(raw, dict):
        return None
    return {
        key: int(raw[key])
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
        if isinstance(raw.get(key), int | float)
    }


def chat_completions(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.3,
    timeout: float = 120.0,
    max_tokens: int | None = None,
    response_format: dict[str, Any] | None = None,
    extra_body: dict[str, Any] | None = None,
) -> CompletionResult:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint.

    Returns the content of the first choice plus its finish_reason.
    """
    url = f"{base_url}/chat/completions"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if response_format is not None:
        body["response_format"] = response_format
    if extra_body:
        body.update(extra_body)

    try:
        resp = get_ai_http_client().post(
            url,
            json=body,
            headers=headers,
            timeout=httpx.Timeout(connect=30, read=timeout, write=timeout, pool=30),
        )
    except httpx.TimeoutException as exc:
        raise AITranscriptionError("AI 请求超时，请检查网络或调大超时时间") from exc
    except httpx.NetworkError as exc:
        raise AITranscriptionError("AI 网络连接失败，请检查服务和网络") from exc
    _raise_for_status(resp)
    data = resp.json()
    return CompletionResult(
        content=completion_content(data, provider_name="AI"),
        finish_reason=completion_finish_reason(data, provider_name="AI"),
        usage=_usage(data),
    )


def chat_completion_chunks(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.3,
    timeout: float = 120.0,
    max_tokens: int | None = None,
    extra_body: dict[str, Any] | None = None,
) -> Iterator[StreamChunk]:
    """Stream text chunks from an OpenAI-compatible ``/chat/completions`` endpoint.

    Yields one StreamChunk per text piece; a final chunk with empty text
    carries the last seen finish_reason (None when the provider omits it).
    """
    url = f"{base_url}/chat/completions"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": True,
    }
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if extra_body:
        body.update(extra_body)

    in_reasoning = False
    last_finish_reason: str | None = None
    last_usage: dict[str, int] | None = None
    try:
        stream_context = get_ai_http_client().stream(
            "POST", url, json=body, headers=headers, timeout=timeout
        )
    except httpx.TimeoutException as exc:
        raise AITranscriptionError("AI 请求超时，请检查网络或调大超时时间") from exc
    except httpx.NetworkError as exc:
        raise AITranscriptionError("AI 网络连接失败，请检查服务和网络") from exc
    with stream_context as resp:
        _raise_for_status(resp)
        for line in resp.iter_lines():
            line = line.strip()
            if not line or not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                data = json.loads(data_str)
            except json.JSONDecodeError:
                continue
            last_usage = _usage(data) or last_usage
            finish_reason = stream_finish_reason(data, provider_name="AI")
            if finish_reason is not None:
                last_finish_reason = finish_reason
            delta = stream_delta(data, provider_name="AI")
            if delta is None:
                continue
            reasoning = delta.get("reasoning_content")
            if reasoning:
                if not in_reasoning:
                    in_reasoning = True
                    yield StreamChunk("<think>")
                yield StreamChunk(reasoning)
            content = delta.get("content")
            if content:
                if in_reasoning:
                    in_reasoning = False
                    yield StreamChunk("</think>\n\n")
                yield StreamChunk(content)

    if in_reasoning:
        yield StreamChunk("</think>\n\n")
    yield StreamChunk("", finish_reason=last_finish_reason, usage=last_usage)
