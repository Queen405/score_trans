from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.exec.history import actions
from score_trans.exec.tasks.recognition import RecognitionSession
from score_trans.models.common.messages import msg
from score_trans.models.history.entities import HistoryPage
from score_trans.services.history.history_service import HistoryService


def test_recognition_session_releases_previews_on_retry_and_replacement(monkeypatch):
    session = RecognitionSession()
    monkeypatch.setattr(actions, "recognition_session", session)
    client = TestClient(create_app(auth_disabled=True))
    session.begin("first", 1, 1, 1, "score.png", "omr")
    session.begin("parallel", 1, 2, 2, "second.png", "omr")
    session.record(
        "first",
        "running",
        "HEADERS_done",
        msg("progress.HEADERS_done"),
        overlay=b"header",
    )
    session.record(
        "parallel",
        "running",
        "HEADS_done",
        msg("progress.HEADS_done"),
        overlay=b"notes",
    )

    def preview(task_id):
        event = next(
            event
            for event in reversed(client.get("/history/recognition").json()["events"])
            if event["task_id"] == task_id and event["has_overlay"]
        )
        return f"/history/recognition/{task_id}/overlay/{event['id']}"

    first_url = preview("first")
    assert client.get(first_url).content == b"header"
    session.record("first", "running", "retry", msg("progress.retry"))
    assert client.get(first_url).status_code == 404
    session.record(
        "first", "running", "HEADS_done", msg("progress.HEADS_done"), overlay=b"retry"
    )
    latest_url = preview("first")
    assert client.get(latest_url).content == b"retry"

    session.begin("replacement", 1, 1, 1, "score.png", "omr")
    session.record("first", "running", "late", msg("progress.failed"), overlay=b"old")
    assert client.get(latest_url).status_code == 404
    assert client.get(preview("parallel")).content == b"notes"
    assert [
        event.stage for event in session.feed().events if event.task_id == "first"
    ] == [
        "queued",
        "HEADERS_done",
        "retry",
        "HEADS_done",
        "superseded",
    ]


def test_history_reopens_without_the_legacy_recognition_tables(tmp_path):
    db = tmp_path / "history.db"
    history = HistoryService(db)
    batch = history.create_batch(
        [HistoryPage(input_file_name="score.png", input_file_id="image")],
        jianpu_text="1 |",
    )
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE history_recognition_attempt (task_id TEXT PRIMARY KEY)"
        )
        conn.execute(
            "CREATE TABLE history_recognition_event (task_id TEXT REFERENCES history_recognition_attempt)"
        )
        conn.execute("INSERT INTO history_recognition_attempt VALUES ('old')")
        conn.execute("INSERT INTO history_recognition_event VALUES ('old')")

    saved = HistoryService(db).get_batch(batch.id)
    assert saved is not None and saved.jianpu_text == "1 |"
    assert saved.pages[0].input_file_id == "image"
    with sqlite3.connect(db) as conn:
        assert (
            conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'history_recognition_%'"
            ).fetchall()
            == []
        )
    assert RecognitionSession().feed().events == []


def test_recognition_progress_survives_events_without_a_percentage():
    session = RecognitionSession()
    session.begin("page", 1, 1, 1, "score.png", "omr")
    session.record(
        "page", "running", "HEADS_done", msg("progress.HEADS_done"), progress=27
    )
    session.record("page", "running", "retry", msg("progress.retry"))
    session.record("page", "running", "GRID", msg("progress.GRID"), progress=15)
    session.record("page", "running", "convert", msg("progress.convert"), progress=55)

    assert [event.progress for event in session.feed().events] == [None, 27, 27, 27, 55]
