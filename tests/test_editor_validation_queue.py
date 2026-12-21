"""交互校验的串行执行、请求取消和窗口隔离。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.exec.syntax.actions import SyntaxActions
from score_trans.models.syntax.schemas import (
    SyntaxValidateRequest,
    SyntaxValidateResponse,
)
from score_trans.services.syntax.editor_queue import EditorValidationQueue
from score_trans.services.syntax.validator import SyntaxValidator


def test_editor_http_requests_share_queue_without_blocking_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = Event(), Event()
    original = SyntaxValidator.validate_document

    def gated(self, text, **kwargs):
        if text == "w1 |":
            started.set()
            assert release.wait(5)
        return original(self, text, **kwargs)

    monkeypatch.setattr(SyntaxValidator, "validate_document", gated)
    with (
        TestClient(create_app(auth_disabled=True)) as client,
        ThreadPoolExecutor(2) as pool,
    ):

        def submit(text: str, purpose: str = "editor"):
            return client.post(
                "/syntax/validate",
                json={
                    "editor_session_id": "workspace",
                    "jianpu_text": text,
                    "purpose": purpose,
                },
            )

        first = pool.submit(submit, "w1 |")
        try:
            assert started.wait(3)
            assert submit("w2 |", "publication").status_code == 200
            assert not first.done()
            second = pool.submit(submit, "w3 |")
            assert first.result(timeout=3).status_code == 409
        finally:
            release.set()
        assert second.result(timeout=3).json() == {"diagnostics": [], "lyrics": []}


def test_busy_editor_only_runs_latest_pending_request() -> None:
    started, release, stopped = Event(), Event(), Event()
    seen: list[str] = []
    expected = SyntaxValidateResponse(diagnostics=[])

    def first(check: Callable[[], None]) -> SyntaxValidateResponse:
        seen.append("first")
        started.set()
        assert release.wait(5)
        try:
            check()
        finally:
            stopped.set()
        pytest.fail("旧正文未取消")

    def latest(check: Callable[[], None]) -> SyntaxValidateResponse:
        assert stopped.is_set()
        check()
        seen.append("latest")
        return expected

    async def exercise() -> None:
        queue = EditorValidationQueue()
        active = asyncio.create_task(queue.submit("a", first))
        assert await asyncio.to_thread(started.wait, 3)
        try:
            pending = asyncio.create_task(
                queue.submit("a", lambda _: pytest.fail("过期正文被执行"))
            )
            assert await asyncio.wait_for(active, 1) is None
            new = asyncio.create_task(queue.submit("a", latest))
            assert await asyncio.wait_for(pending, 1) is None
            other = await asyncio.wait_for(queue.submit("b", lambda _: expected), 1)
            assert other is expected
            assert seen == ["first"]
        finally:
            release.set()
        assert await asyncio.wait_for(new, 2) is expected
        assert seen == ["first", "latest"]

    asyncio.run(exercise())


def test_disconnect_stops_running_job_and_releases_editor() -> None:
    started, release, stopped = Event(), Event(), Event()

    def run(check: Callable[[], None]) -> SyntaxValidateResponse:
        started.set()
        assert release.wait(5)
        try:
            check()
        except asyncio.CancelledError:
            stopped.set()
            raise
        pytest.fail("断开的请求仍在运行")

    async def exercise() -> None:
        queue = EditorValidationQueue()
        work = asyncio.create_task(queue.submit("a", run))
        assert await asyncio.to_thread(started.wait, 3)
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
        release.set()
        assert await asyncio.to_thread(stopped.wait, 2)
        expected = SyntaxValidateResponse(diagnostics=[])
        assert await queue.submit("a", lambda _: expected) is expected

    asyncio.run(exercise())


def test_validation_checks_cancellation_during_diagnostics() -> None:
    checkpoints = 0

    def check() -> None:
        nonlocal checkpoints
        checkpoints += 1
        if checkpoints == 5:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        validate_jianpu_document(
            "1=C\n4/4\n" + "w1 2 & w4 |\n" * 400,
            check_measure_durations=True,
            checkpoint=check,
        )
    assert checkpoints == 5


def test_publication_validation_ignores_editor_session_and_disconnect() -> None:
    async def disconnected() -> None:
        pytest.fail("正式输出不应订阅编辑器取消事件")

    async def exercise() -> None:
        request = SyntaxValidateRequest(
            purpose="publication", editor_session_id="same", jianpu_text="4/4\n1 |"
        )
        result = await SyntaxActions().validate(request, disconnected)
        assert (
            result and result.diagnostics[0].description.key == "diagnostic.underfull"
        )

    asyncio.run(exercise())
