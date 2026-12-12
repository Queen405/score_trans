"""交互校验只执行当前编辑会话的最新正文。不同窗口和正式输出互不取消。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event
from time import monotonic, sleep

from ...models.syntax.schemas import SyntaxValidateResponse

_Checkpoint = Callable[[], None]
_Validate = Callable[[_Checkpoint], SyntaxValidateResponse]

# 仅交互校验分片。耗时很短的校验和正式输出不承担调度开销。
_SLICE_SECONDS = 0.003
_YIELD_SECONDS = 0.00025


@dataclass(slots=True)
class _Job:
    validate: _Validate
    result: asyncio.Future[SyntaxValidateResponse | None]
    stop: Event = field(default_factory=Event)
    deadline: float = 0.0

    def checkpoint(self) -> None:
        if self.stop.is_set():
            raise asyncio.CancelledError
        if monotonic() >= self.deadline:
            # 原谱文件读取和分块发送同样需要解释器，限制连续计算的时间。
            sleep(_YIELD_SECONDS)
            self.deadline = monotonic() + _SLICE_SECONDS

    def run(self) -> SyntaxValidateResponse | None:
        try:
            self.deadline = monotonic() + _SLICE_SECONDS
            self.checkpoint()
            return self.validate(self.checkpoint)
        except asyncio.CancelledError:
            return None

    def supersede(self) -> None:
        self.stop.set()
        if not self.result.done():
            self.result.set_result(None)

    async def execute(self) -> None:
        try:
            result = await asyncio.to_thread(self.run)
        except Exception as error:
            if not self.result.done():
                self.result.set_exception(error)
        else:
            if not self.result.done():
                self.result.set_result(result)


@dataclass(slots=True)
class _Session:
    active: _Job
    pending: _Job | None = None
    worker: asyncio.Task[None] | None = None

    def replace_pending(self, job: _Job) -> None:
        self.active.supersede()
        if self.pending is not None:
            self.pending.supersede()
        self.pending = job


class EditorValidationQueue:
    """会话表只由应用事件循环更新。工作线程仅操作自己的校验上下文。"""

    def __init__(self) -> None:
        self._sessions: dict[str, _Session] = {}

    async def submit(
        self, session_id: str, validate: _Validate
    ) -> SyntaxValidateResponse | None:
        job = _Job(validate, asyncio.get_running_loop().create_future())
        session = self._sessions.get(session_id)
        if session is None:
            session = _Session(job)
            self._sessions[session_id] = session
            session.worker = asyncio.create_task(self._drain(session_id, session))
        else:
            session.replace_pending(job)
        try:
            return await job.result
        finally:
            if job.result.cancelled():
                job.stop.set()

    async def _drain(self, session_id: str, session: _Session) -> None:
        # HTTP 请求结束不代表工作线程退出。必须等旧线程让出执行权再启动下一份正文。
        try:
            while True:
                await session.active.execute()
                if session.pending is None:
                    return
                session.active, session.pending = session.pending, None
        finally:
            session.active.supersede()
            if session.pending is not None:
                session.pending.supersede()
            del self._sessions[session_id]
