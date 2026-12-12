"""Shared httpx-based OpenAI-compatible chat completions client for OCR."""

from __future__ import annotations

from typing import Any

import httpx

from ....utils.openai_request import completion_request
from ....utils.openai_response import completion_content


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
) -> str:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint."""
    url, headers, body = completion_request(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        response_format=response_format,
    )

    resp = httpx.post(url, json=body, headers=headers, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return completion_content(data, provider_name="OCR")
