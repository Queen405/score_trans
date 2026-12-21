from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
import time
from bisect import bisect_right
from pathlib import Path
from threading import Lock

from ...models.common.messages import LocalizedMessage, msg
from ...models.history.recognition import (
    RecognitionEngine,
    RecognitionEvent,
    RecognitionFeed,
    RecognitionPhaseRequest,
    RecognitionStatus,
)
from ...models.tasks.entities import OmrObservation
from ..composition import shared_history_service

_log = logging.getLogger(__name__)
_MAX_OVERLAY_BYTES = 16 * 1024 * 1024


class RecognitionSession:
    def __init__(self) -> None:
        self._lock = Lock()
        self._cursor = 0
        self._events: list[RecognitionEvent] = []
        self._latest: dict[str, RecognitionEvent] = {}
        self._active_pages: dict[int, str] = {}
        self._overlays: dict[str, tuple[int, bytes]] = {}

    def begin(
        self,
        task_id: str,
        batch_id: int,
        page_id: int,
        page_number: int,
        file_name: str,
        engine: RecognitionEngine,
    ) -> None:
        with self._lock:
            previous = self._active_pages.get(page_id)
            if previous:
                self._record_locked(
                    previous, "failed", "superseded", msg("progress.replaced")
                )
            self._append(
                RecognitionEvent(
                    id=self._cursor + 1,
                    task_id=task_id,
                    batch_id=batch_id,
                    page_id=page_id,
                    page_number=page_number,
                    file_name=file_name,
                    engine=engine,
                    time=time.time(),
                    status="queued",
                    stage="queued",
                    message=msg("progress.queued"),
                )
            )
            self._active_pages[page_id] = task_id

    def _append(self, event: RecognitionEvent) -> None:
        self._events.append(event)
        self._latest[event.task_id] = event
        self._cursor = event.id

    def record(
        self,
        task_id: str,
        status: RecognitionStatus,
        stage: str,
        message: LocalizedMessage,
        *,
        progress: int | None = None,
        overlay: bytes | None = None,
    ) -> None:
        with self._lock:
            self._record_locked(task_id, status, stage, message, progress, overlay)

    def _record_locked(
        self,
        task_id: str,
        status: RecognitionStatus,
        stage: str,
        message: LocalizedMessage,
        progress: int | None = None,
        overlay: bytes | None = None,
    ) -> None:
        previous = self._latest.get(task_id)
        if previous is None or previous.status in ("saved", "failed"):
            return
        if progress is not None and previous.progress is not None:
            progress = max(progress, previous.progress)
        elif progress is None:
            progress = previous.progress
        event_id = self._cursor + 1
        current_overlay = self._overlays.get(task_id)
        if (
            overlay is not None
            and current_overlay is not None
            and overlay == current_overlay[1]
        ):
            overlay = None
        if overlay is not None:
            self._overlays[task_id] = (event_id, overlay)
        if status in ("saved", "failed"):
            self._active_pages.pop(previous.page_id, None)
        if status in ("saved", "failed") or stage == "retry":
            self._overlays.pop(task_id, None)
        self._append(
            previous.model_copy(
                update={
                    "id": event_id,
                    "time": time.time(),
                    "status": status,
                    "stage": stage,
                    "message": message,
                    "progress": progress,
                    "has_overlay": overlay is not None,
                }
            )
        )

    def feed(self, after: int | None = None) -> RecognitionFeed:
        with self._lock:
            start = (
                bisect_right(self._events, after, key=lambda event: event.id)
                if after is not None
                else 0
            )
            return RecognitionFeed(cursor=self._cursor, events=self._events[start:])

    def overlay(self, task_id: str, event_id: int) -> bytes | None:
        with self._lock:
            current = self._overlays.get(task_id)
            if current is not None and current[0] == event_id:
                return current[1]
            return None

    async def stream(self, after: int) -> AsyncGenerator[RecognitionFeed | None, None]:
        while True:
            result = self.feed(after)
            if result.events:
                after = result.cursor
                yield result
            else:
                yield None
                await asyncio.sleep(0.15)

    def record_phase(self, task_id: str, req: RecognitionPhaseRequest) -> None:
        phase = req.phase
        messages = {
            "transcribing": msg("progress.transcribing"),
            "saving": msg("progress.saving"),
            "failed": msg("progress.saveFailed"),
        }
        status = "failed" if phase == "failed" else "running"
        self.record(
            task_id,
            status,
            phase,
            messages[phase],
        )

    def forget(self, batch_id: int | None = None) -> None:
        with self._lock:
            for task_id, event in list(self._latest.items()):
                if batch_id is not None and event.batch_id != batch_id:
                    continue
                if self._active_pages.get(event.page_id) == task_id:
                    self._active_pages.pop(event.page_id)
                self._latest.pop(task_id)
                self._overlays.pop(task_id, None)
            self._events = (
                [event for event in self._events if event.batch_id != batch_id]
                if batch_id is not None
                else []
            )


recognition_session = RecognitionSession()


class RecognitionTrace:
    def __init__(
        self, task_id: str, page_id: int, file_id: str, engine: RecognitionEngine
    ) -> None:
        page = shared_history_service().get_page(page_id)
        if page is None or page.input_file_id != file_id:
            raise ValueError("识别任务与历史页的输入文件不匹配")
        self.task_id = task_id
        self.engine = engine
        recognition_session.begin(
            task_id,
            page.batch_id,
            page.id,
            page.position + 1,
            page.input_file_name,
            engine,
        )

    def record(
        self,
        status: RecognitionStatus,
        stage: str,
        message: LocalizedMessage,
        *,
        progress: int | None = None,
    ) -> None:
        recognition_session.record(
            self.task_id, status, stage, message, progress=progress
        )

    def observe(self, event: OmrObservation) -> None:
        path: Path | None = event.overlay_path
        if path is None:
            self.record("running", event.stage, event.message, progress=event.progress)
            return
        try:
            with path.open("rb") as stream:
                overlay = stream.read(_MAX_OVERLAY_BYTES + 1)
            if 0 < len(overlay) <= _MAX_OVERLAY_BYTES:
                recognition_session.record(
                    self.task_id,
                    "running",
                    event.stage + "_done",
                    event.message,
                    progress=event.progress,
                    overlay=overlay,
                )
        except OSError:
            _log.warning("Could not read live OMR overlay at %s", path, exc_info=True)
