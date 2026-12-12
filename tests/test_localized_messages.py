from __future__ import annotations

import ast
import asyncio
import json
import re
import sqlite3
from pathlib import Path
from xml.etree.ElementTree import ParseError

import pytest
from score_trans.dao.tasks.task_dao import TaskDao
from score_trans.exec.tasks.recognition import RecognitionSession
from score_trans.models.common.errors import ExternalToolError, OCRError, failure
from score_trans.models.common.messages import LocalizedMessage, msg, technical
from score_trans.models.history.entities import HistoryPage
from score_trans.models.history.schemas import PageUpdate
from score_trans.models.syntax.schemas import _DIAGNOSTICS
from score_trans.services.history.history_service import HistoryService
from score_trans.services.recognize.audiveris_events import (
    _OMR_STAGE_NAMES,
    _observe_audiveris,
)
from score_trans.services.tasks.task_service import TaskManager

ROOT = Path(__file__).parents[1]
CATALOG = json.loads(
    (ROOT / "desktop/src/renderer/src/i18n/messages.json").read_text(encoding="utf8")
)


def test_message_catalog_covers_backend_keys_and_diagnostic_templates() -> None:
    used = set()
    for path in (ROOT / "backend/score_trans").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        prefixes = {
            arg
            for call in ast.walk(tree)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "startswith"
            and call.args
            for arg in ast.walk(call.args[0])
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.fullmatch(
                    r"(?:issue|warning|diagnostic|progress)\.[\w.]+", node.value
                )
            ):
                if node not in prefixes and not node.value.endswith("."):
                    used.add(node.value)
    assert used <= CATALOG.keys()
    for key, chinese in _DIAGNOSTICS.items():
        assert CATALOG[key][0] == chinese, key
    for key, (chinese, english) in CATALOG.items():
        assert chinese.strip() and english.strip(), key
        assert not re.search("[一-龥]", english), key
        assert not re.search(r"\bundefined\b", english), key


def test_all_omr_start_and_end_events_have_distinct_translations(
    tmp_path: Path,
) -> None:
    seen = []
    observe = _observe_audiveris(tmp_path, seen.append)
    for stage in _OMR_STAGE_NAMES:
        observe("StepMonitoring | " + stage)
        observe("SCORE_TRANS_STEP_DONE " + stage)
        start, done = seen[-2:]
        assert start.message.key == f"progress.{stage}"
        assert done.message.key == f"progress.{stage}_done"
        assert CATALOG[start.message.key][1] != CATALOG[done.message.key][1]


def test_recognition_snapshot_and_reconnect_preserve_stage_and_messages() -> None:
    session = RecognitionSession()
    session.begin("t", 1, 2, 1, "曲目.png", "omr")
    cursor = session.feed().cursor
    session.record("t", "running", "omr", msg("progress.prepare"), progress=10)
    session.record("t", "running", "omr", msg("progress.recognized"), progress=45)
    assert session.feed(cursor).events == session.feed().events[1:]
    assert [x.message.key for x in session.feed(cursor).events] == [
        "progress.prepare",
        "progress.recognized",
    ]


@pytest.mark.parametrize("error", [OCRError, ExternalToolError])
def test_service_details_are_sanitized_before_serialization(
    error: type[Exception],
) -> None:
    detail = 'Authorization: Bearer abc123\napi_key="private123" token=example123&x=1 sk-123456789'
    item = failure(error(detail))
    assert item.key in ("issue.ocr", "issue.omr")
    assert item.detail and item.detail.count("[redacted]") == 4
    assert all(
        value not in item.model_dump_json()
        for value in ("abc123", "private123", "example123", "sk-123456789")
    )
    assert LocalizedMessage.model_validate_json(item.model_dump_json()) == item
    assert msg("issue.fileId", id="曲目.xml").params == {"id": "曲目.xml"}


def test_details_remove_entire_quoted_values_and_multi_part_headers() -> None:
    detail = (
        "Cookie: id=first; session=second\n"
        'Authorization: Digest username="user", response="secret"\n'
        r'{"password":"a b\\\"c d","apiKey":"e f"}'
    )
    item = technical("issue.operation", detail)
    assert item.detail == (
        "Cookie: [redacted]\nAuthorization: [redacted]\n"
        '{"password":[redacted],"apiKey":[redacted]}'
    )
    assert LocalizedMessage.model_validate_json(item.model_dump_json()) == item


def test_xml_error_keeps_coordinates_and_original() -> None:
    exc = ParseError("mismatched tag: line 2, column 24")
    exc.position = (2, 24)
    result = failure(exc)
    assert result.key == "issue.xml"
    assert result.params == {"line": 2, "column": 24}
    assert result.detail == str(exc)


def test_legacy_history_preserves_text_and_new_issues_round_trip(
    tmp_path: Path,
) -> None:
    db = tmp_path / "history.db"
    service = HistoryService(db)
    page = service.create_batch([HistoryPage(input_file_name="test.png")]).pages[0]
    with sqlite3.connect(db) as con:
        con.execute("ALTER TABLE history_page DROP COLUMN issues_json")
        con.execute("UPDATE history_page SET error_message='之前的错误'")
        con.execute("PRAGMA user_version=19")
    service = HistoryService(db)
    assert service.get_page(page.id).error_message == [
        msg("issue.original", text="之前的错误")
    ]
    messages = [
        technical("issue.omr", "token=private-test"),
        msg("warning.anchor", page=1, count=2),
    ]
    service.update_page(page.id, PageUpdate(error_message=messages))
    assert HistoryService(db).get_page(page.id).error_message == messages
    with sqlite3.connect(db) as con:
        text, wire = con.execute(
            "SELECT error_message,issues_json FROM history_page"
        ).fetchone()
        assert text == "之前的错误"
        assert "private-test" not in wire
    service.update_page(page.id, PageUpdate(error_message=[]))
    assert HistoryService(db).get_page(page.id).error_message == []


def test_legacy_task_and_new_error_agree_across_sse_poll_and_restart(
    tmp_path: Path,
) -> None:
    path = tmp_path / "tasks.db"
    dao = TaskDao(path)
    with sqlite3.connect(path) as con:
        con.execute("ALTER TABLE task_state DROP COLUMN message_json")
        con.execute("ALTER TABLE task_state DROP COLUMN error_json")
        con.execute(
            "INSERT INTO task_state(task_id,status,message,error,created_at,updated_at) VALUES ('legacy','failed','old','old',1,1)"
        )
    dao = TaskDao(path)
    assert dao.load_statuses(["legacy"], 0)[0].error == msg(
        "issue.original", text="old"
    )
    item = technical("issue.xml", "bad XML")

    async def check() -> None:
        manager = TaskManager(dao=dao)
        task_id = await manager.create_task()
        await manager.fail(task_id, item)
        stream = manager.global_events()
        event = json.loads((await anext(stream)).removeprefix("data: "))
        await stream.aclose()
        assert event["error"] == item.model_dump()
        fresh = TaskManager(dao=TaskDao(path))
        assert (await fresh.batch_status([task_id])).statuses[0].error == item
        assert (await fresh.get_detail(task_id)).error == item

    asyncio.run(check())
