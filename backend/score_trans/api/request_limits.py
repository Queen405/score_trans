from __future__ import annotations

import json
from dataclasses import dataclass

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..models.common.messages import msg

UPLOAD_PATHS = frozenset(
    {
        "/export/pdf",
        "/files/upload",
        "/pipeline",
        "/recognize",
    }
)


class RequestBodyLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int,
        paths: set[str] | frozenset[str] = UPLOAD_PATHS | {"/ai/review-tasks"},
    ) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be greater than zero")
        self.app = app
        self.max_bytes = max_bytes
        self.paths = frozenset(paths)

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http" or scope.get("path") not in self.paths:
            await self.app(scope, receive, send)
            return

        stream = _UploadStream(self.max_bytes, receive, send)
        content_length = _content_length(scope)
        if content_length is not None and content_length > self.max_bytes:
            await stream.reject()
            return

        try:
            await self.app(scope, stream.read, stream.write)
        except Exception:
            if not stream.exceeded:
                raise
        if stream.exceeded:
            await stream.reject()


@dataclass(slots=True)
class _UploadStream:
    """请求独占计数和响应状态，超限后不得再次发送响应头。"""

    max_bytes: int
    receive: Receive
    send: Send
    received: int = 0
    started: bool = False
    exceeded: bool = False

    async def read(self) -> Message:
        if self.exceeded:
            return {"type": "http.disconnect"}
        message = await self.receive()
        if message["type"] == "http.request":
            self.received += len(message.get("body", b""))
            if self.received > self.max_bytes:
                self.exceeded = True
                await self.reject()
                return {"type": "http.disconnect"}
        return message

    async def write(self, message: Message) -> None:
        if self.exceeded:
            return
        if message["type"] == "http.response.start":
            self.started = True
        await self.send(message)

    async def reject(self) -> None:
        if self.started:
            return
        self.started = True
        body = json.dumps(
            {
                "error": msg("issue.uploadLimit", limit=self.max_bytes).model_dump(
                    exclude_none=True
                ),
                "stage": "upload",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await self.send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"connection", b"close"),
                ],
            }
        )
        await self.send(
            {
                "type": "http.response.body",
                "body": body,
                "more_body": False,
            }
        )


def _content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name.lower() != b"content-length":
            continue
        try:
            parsed = int(value)
        except ValueError:
            return None
        return max(parsed, 0)
    return None
