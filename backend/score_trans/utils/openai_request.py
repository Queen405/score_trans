"""生成聊天、视觉转写与 OCR 共用的请求。模型能力由调用方决定，传输层不猜测模型名称。"""

from __future__ import annotations

from typing import Any


def completion_request(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float,
    max_tokens: int | None,
    response_format: dict[str, Any] | None = None,
    extra_body: dict[str, Any] | None = None,
    stream: bool = False,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    # 省略未指定的字段。向只支持部分参数的模型显式发送 null 可能使请求被拒绝。
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if stream:
        body["stream"] = True
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if response_format is not None:
        body["response_format"] = response_format
    if extra_body:
        body.update(extra_body)
    return f"{base_url.rstrip('/')}/chat/completions", headers, body
