"""SSE 编码只在 HTTP 边界进行，执行层只提供事件与空闲信号。"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing

from ..models.history.recognition import RecognitionFeed
from ..models.tasks.schemas import TaskStatusEvent


async def status_frames(
    events: AsyncGenerator[TaskStatusEvent | RecognitionFeed | None, None],
) -> AsyncGenerator[str, None]:
    # 客户端提前断开也必须释放底层订阅队列。
    async with aclosing(events):
        async for event in events:
            if event is None:
                yield ": keep-alive\n\n"
            else:
                yield f"data: {event.model_dump_json()}\n\n"


def chat_frames(events: Iterator[tuple[str, dict[str, object]]]) -> Iterator[str]:
    for name, data in events:
        payload = json.dumps(data, ensure_ascii=False)
        yield f"event: {name}\ndata: {payload}\n\n"
