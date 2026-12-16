from __future__ import annotations

import asyncio
import inspect
import json
import sqlite3
from threading import Event
from typing import Any

import httpx
import pytest
from score_trans.api.app import create_app
from score_trans.api.streams import chat_frames, status_frames
from score_trans.api.dependencies import (
    get_pipeline_actions,
    get_recognize_actions,
    get_settings_actions,
)
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.dao.tasks.task_dao import TaskDao
from score_trans.exec.pipeline.actions import PipelineActions
from score_trans.exec.recognize.actions import RecognizeActions
from score_trans.exec.settings.actions import SettingsActions
from score_trans.exec.tasks.actions import TaskActions
from score_trans.exec.tasks.background import run_sync_task
from score_trans.models.common.messages import msg
from score_trans.models.recognize.schemas import RecognizeResponse
from score_trans.models.settings.config import ToolConfig
from score_trans.models.tasks.entities import TaskProgress, TaskStatus
from score_trans.services.files.upload_service import UploadService
from score_trans.services.settings.settings_service import SettingsService
from score_trans.services.tasks.task_service import TaskManager


def _event_data(chunk: str) -> dict:
    assert chunk.startswith("data: ")
    return json.loads(chunk.removeprefix("data: ").strip())


def test_global_stream_reports_progress_without_result() -> None:
    async def scenario() -> list[dict]:
        manager = TaskManager()
        task_id = await manager.create_task()

        async def finish_task() -> None:
            await manager.update(
                task_id,
                status=TaskStatus.RUNNING,
                stage="work",
                percent=42,
                message=msg("progress.start"),
            )
            await manager.complete(task_id, {"ok": True})

        asyncio.create_task(finish_task())
        events: list[dict] = []
        async for chunk in status_frames(manager.global_events()):
            if chunk.startswith(":"):
                continue
            events.append(_event_data(chunk))
            if events[-1]["status"] == "completed":
                break
        return events

    events = asyncio.run(scenario())

    assert events[0]["status"] == "pending"
    assert any(event["stage"] == "work" and event["percent"] == 42 for event in events)
    assert events[-1]["status"] == "completed"
    assert "result" not in events[-1]


def test_run_sync_task_updates_task_to_completed() -> None:
    async def scenario() -> dict:
        actions = TaskActions()
        task_id = await actions.create_task()

        def action(progress):
            progress("work", 33, msg("progress.start"))
            return RecognizeResponse(
                musicxml_file_id="done", musicxml_filename="score.xml"
            )

        await run_sync_task(task_id, actions, action)
        event = await actions.get_event(task_id)
        assert event is not None
        return event.model_dump()

    event = asyncio.run(scenario())

    assert event["status"] == "completed"
    assert event["percent"] == 100
    assert event["result"]["kind"] == "recognition"
    assert event["result"]["musicxml_file_id"] == "done"


def test_omr_routes_share_a_live_limit_without_interrupting_active_pages(
    tmp_path,
) -> None:
    async def scenario() -> None:
        dao = SettingsDao(tmp_path / "settings.db")
        settings = SettingsService(dao)
        app = create_app(auth_disabled=True)
        app.state.task_actions = TaskActions(TaskManager())
        uploads = UploadService(ToolConfig(work_dir=tmp_path))
        loop = asyncio.get_running_loop()
        started: asyncio.Queue[str] = asyncio.Queue()
        page_names = "abcdef"
        proceed = {name: Event() for name in page_names}

        def recognize(input_path, **_: Any) -> RecognizeResponse:
            page = input_path.read_text(encoding="utf-8")
            loop.call_soon_threadsafe(started.put_nowait, page)
            assert proceed[page].wait(10), f"Timed out waiting to release page {page}"
            return RecognizeResponse(
                musicxml_file_id=page, musicxml_filename=page + ".xml"
            )

        pipeline = PipelineActions(uploads=uploads, settings=settings)
        pipeline.run_pipeline_from_path = recognize
        recognize_actions = RecognizeActions(uploads=uploads, settings=settings)
        recognize_actions.recognize_from_path = recognize
        dao.set("enable_omr_ocr", "0")
        app.dependency_overrides[get_pipeline_actions] = lambda: pipeline
        app.dependency_overrides[get_recognize_actions] = lambda: recognize_actions
        app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(
            settings
        )
        tasks: dict[str, asyncio.Task] = {}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:

            async def submit(page: str) -> None:
                if page in "ac":
                    file = tmp_path / f"{page}.png"
                    file.write_text(page, encoding="utf-8")
                    response = await client.post(
                        "/pipeline/by-file-id", json={"file_id": uploads.register(file)}
                    )
                else:
                    response = await client.post(
                        "/recognize", files={"file": (f"{page}.png", page)}
                    )
                response.raise_for_status()
                task_id = response.json()["task_id"]
                tasks[page] = next(
                    task
                    for task in app.state.task_actions.runtime.pending
                    if task.get_name() == f"score-trans:{task_id}"
                )

            async def set_limit(limit: int) -> None:
                response = await client.put(
                    "/settings", json={"omr_max_parallel_pages": limit}
                )
                response.raise_for_status()
                assert response.json()["omr_max_parallel_pages"] == limit

            async def started_page() -> str:
                return await asyncio.wait_for(started.get(), 2)

            try:
                response = await client.get("/settings")
                assert response.json()["omr_max_parallel_pages"] == 2
                for invalid in [0, 5, 2.5, True]:
                    response = await client.put(
                        "/settings", json={"omr_max_parallel_pages": invalid}
                    )
                    assert response.status_code == 422
                for page in "abcd":
                    await submit(page)
                running = {await started_page(), await started_page()}
                assert running == {"a", "b"}
                assert started.empty()
                await set_limit(4)
                assert {await started_page(), await started_page()} == {"c", "d"}

                await set_limit(1)
                await submit("e")
                await submit("f")
                for page in "abc":
                    proceed[page].set()
                    await tasks[page]
                assert not tasks["d"].done()
                assert started.empty()
                proceed["d"].set()
                first = await started_page()
                assert first in "ef"
                assert started.empty()
                proceed[first].set()
                second = await started_page()
                assert {first, second} == {"e", "f"}
                assert (
                    SettingsService(SettingsDao(dao.db_path)).omr_max_parallel_pages()
                    == 1
                )
            finally:
                for event in proceed.values():
                    event.set()
                await asyncio.gather(*tasks.values())

    asyncio.run(scenario())


def test_task_manager_cleans_expired_terminal_tasks() -> None:
    clock = {"now": 100.0}
    manager = TaskManager(terminal_ttl_seconds=10, time_func=lambda: clock["now"])
    task_id = asyncio.run(manager.create_task())

    asyncio.run(manager.complete(task_id, {"ok": True}))
    assert asyncio.run(manager.get_detail(task_id)) is not None

    clock["now"] = 111.0

    assert asyncio.run(manager.cleanup_expired()) == 1
    assert asyncio.run(manager.get_detail(task_id)) is None


def test_task_manager_marks_interrupted_tasks_failed_on_recovery(tmp_path) -> None:
    dao = TaskDao(tmp_path / "tasks.db")
    interrupted = TaskManager(dao=dao, time_func=lambda: 100.0)
    task_id = asyncio.run(interrupted.create_task())
    asyncio.run(
        interrupted.update(
            task_id,
            status=TaskStatus.RUNNING,
            stage="omr",
            percent=99,
            message=msg("progress.start"),
        )
    )

    recovered = asyncio.run(
        TaskManager(
            dao=dao,
            time_func=lambda: 200.0,
            terminal_ttl_seconds=30.0,
        ).get_detail(task_id)
    )

    assert recovered is not None
    assert recovered.status == TaskStatus.FAILED
    assert recovered.percent == 99
    assert recovered.expires_at == 230.0
    assert recovered.error == msg("progress.restart")


def test_task_dao_load_active_only_returns_recoverable_statuses(tmp_path) -> None:
    dao = TaskDao(tmp_path / "tasks.db")
    for status in TaskStatus:
        dao.save(
            TaskProgress(
                task_id=status.value,
                status=status,
                expires_at=200.0,
            )
        )

    active = dao.load_active(now=100.0)

    assert {progress.status for progress in active} == {
        TaskStatus.PENDING,
        TaskStatus.RUNNING,
    }


def test_task_dao_unknown_status_becomes_failed_diagnostic(tmp_path) -> None:
    dao = TaskDao(tmp_path / "tasks.db")
    with sqlite3.connect(dao.db_path) as conn:
        conn.execute(
            """
            INSERT INTO task_state (
                task_id, status, stage, percent, message,
                created_at, updated_at
            )
            VALUES ('corrupt', 'paused-by-old-version', 'legacy', 17, 'old', 1, 2)
            """
        )

    progress = dao.load("corrupt")

    assert progress is not None
    assert progress.status == TaskStatus.FAILED
    assert progress.error and "paused-by-old-version" in (progress.error.detail or "")


def test_schedule_background_task_tracks_until_done() -> None:
    async def scenario() -> tuple[int, int]:
        app = create_app()

        async def work() -> None:
            await asyncio.sleep(0)

        task = app.state.task_actions.runtime.schedule("abc123", work())
        before = len(app.state.task_actions.runtime.pending)
        await task
        await asyncio.sleep(0)
        after = len(app.state.task_actions.runtime.pending)
        return before, after

    before, after = asyncio.run(scenario())

    assert before == 1
    assert after == 0


def test_app_shutdown_clears_completed_tasks_left_in_registry() -> None:
    async def scenario() -> int:
        app = create_app()
        task = asyncio.create_task(asyncio.sleep(0))
        app.state.task_actions.runtime.pending.add(task)
        await task

        await asyncio.wait_for(
            app.state.task_actions.runtime.shutdown(),
            timeout=0.1,
        )
        return len(app.state.task_actions.runtime.pending)

    assert asyncio.run(scenario()) == 0


def test_schedule_background_task_rejects_registration_during_shutdown() -> None:
    async def scenario() -> str:
        app = create_app()
        await app.state.task_actions.runtime.shutdown()
        coro = asyncio.sleep(0)

        with pytest.raises(RuntimeError, match="shutting down"):
            app.state.task_actions.runtime.schedule("too-late", coro)

        return inspect.getcoroutinestate(coro)

    assert asyncio.run(scenario()) == inspect.CORO_CLOSED


def test_global_task_events_keep_latest_update_when_subscriber_is_slow(
    tmp_path,
) -> None:
    async def scenario() -> tuple[int, int]:
        manager = TaskManager(
            dao=TaskDao(tmp_path / "tasks.db"),
            subscriber_queue_size=1,
        )
        events = status_frames(manager.global_events())
        first_event = asyncio.create_task(anext(events))
        await asyncio.sleep(0)
        assert len(manager._subscribers) == 1

        manager._broadcast(TaskProgress(task_id="task", percent=1))
        await first_event
        manager._broadcast(TaskProgress(task_id="task", percent=2))
        manager._broadcast(TaskProgress(task_id="task", percent=3))

        latest = _event_data(await anext(events))
        await events.aclose()
        return latest["percent"], len(manager._subscribers)

    percent, subscriber_count = asyncio.run(scenario())

    assert percent == 3
    assert subscriber_count == 0


def test_batch_status_and_detail_are_distinct(tmp_path):
    async def scenario():
        manager = TaskManager(dao=TaskDao(tmp_path / "tasks.db"))
        actions = TaskActions(manager)
        first, second = await manager.create_task(), await manager.create_task()
        result = RecognizeResponse(
            musicxml_file_id="id",
            musicxml_filename="score.xml",
            musicxml_text="x" * 1000,
        )
        await manager.complete(first, result.model_dump())
        await manager.update(second, status=TaskStatus.RUNNING, percent=33)
        batch = await actions.batch_status([first, second, "missing", first])
        assert [x.task_id for x in batch.statuses] == [first, second]
        assert batch.missing_task_ids == ["missing"]
        assert all("result" not in x.model_dump() for x in batch.statuses)
        assert (await actions.get_event(first)).result == result
        # Terminal state can be recovered from SQLite without loading results in status polling.
        recovered = TaskManager(dao=TaskDao(tmp_path / "tasks.db"))
        batch = await recovered.batch_status([first, second])
        assert [x.status for x in batch.statuses] == ["completed", "failed"]
        assert (await recovered.get_detail(first)).result == result.model_dump()

    asyncio.run(scenario())


def test_task_terminal_state_wins_against_late_progress(tmp_path) -> None:
    async def scenario() -> None:
        dao = TaskDao(tmp_path / "tasks.db")
        manager = TaskManager(dao=dao)
        task_id = await manager.create_task()
        await manager.update(task_id, status=TaskStatus.RUNNING)
        stale = await manager.get_detail(task_id)
        await manager.complete(task_id, {"score": True})
        await manager.update(task_id, status=TaskStatus.RUNNING, percent=19)
        await manager.fail(task_id, "late failure")
        dao.save(stale)
        assert (await manager.get_detail(task_id)).status == TaskStatus.COMPLETED
        assert dao.load(task_id).result == {"score": True}

    asyncio.run(scenario())


def test_task_progress_batches_database_writes_and_excludes_cache_clear(
    tmp_path, monkeypatch
) -> None:
    async def scenario() -> None:
        dao = TaskDao(tmp_path / "tasks.db")
        manager = TaskManager(dao=dao, time_func=lambda: 123)
        saved = []
        monkeypatch.setattr(dao, "save", lambda task: saved.append(task))
        task_id = await manager.create_task()
        with pytest.raises(ValueError, match="识别任务"):
            async with manager.cache_maintenance():
                pytest.fail("must exclude active tasks")
        for n in range(100):
            await manager.update(task_id, status=TaskStatus.RUNNING, percent=n)
        await manager.fail(task_id, "end")
        assert [t.status for t in saved] == [
            TaskStatus.PENDING,
            TaskStatus.RUNNING,
            TaskStatus.FAILED,
        ]
        async with manager.cache_maintenance():
            next_task = asyncio.create_task(manager.create_task())
            await asyncio.sleep(0)
            assert not next_task.done()
        assert await next_task

    asyncio.run(scenario())


def test_task_result_schema_discriminates_all_current_engines() -> None:
    import pytest
    from pydantic import TypeAdapter, ValidationError
    from score_trans.models.tasks.schemas import TaskResult

    adapter = TypeAdapter(TaskResult)
    assert set(adapter.json_schema()["discriminator"]["mapping"]) == {
        "pipeline",
        "recognition",
        "review",
        "transcription",
    }
    with pytest.raises(ValidationError):
        adapter.validate_python({"musicxml_file_id": "a", "musicxml_filename": "b"})
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {"kind": "pipeline", "musicxml_file_id": "a", "musicxml_filename": "b"}
        )


def test_omr_limiter_loads_once_per_runtime_without_blocking_the_event_loop() -> None:
    from threading import get_ident

    async def scenario() -> None:
        main_thread = get_ident()
        reads = []

        def load() -> int:
            reads.append(get_ident())
            return 2

        runtime = TaskActions().runtime
        left, right = await asyncio.gather(
            runtime.omr_limit(load), runtime.omr_limit(load)
        )
        assert left is right
        assert len(reads) == 1 and reads[0] != main_thread
        assert TaskActions().runtime.limiter is None

    asyncio.run(scenario())


def test_stream_frames_preserve_unicode_json_and_comment_heartbeats() -> None:
    async def idle():
        yield None

    async def read_idle() -> list[str]:
        return [frame async for frame in status_frames(idle())]

    assert asyncio.run(read_idle()) == [": keep-alive\n\n"]
    (frame,) = chat_frames(iter([("delta", {"content": "音符\n换行"})]))
    assert frame.startswith("event: delta\ndata: ")
    assert frame.endswith("\n\n")
    assert json.loads(frame.splitlines()[1].removeprefix("data: ")) == {
        "content": "音符\n换行"
    }
