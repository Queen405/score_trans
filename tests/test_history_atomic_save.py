from __future__ import annotations

import sqlite3
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import get_history_actions
from score_trans.dao.history.history_dao import HistoryDao
from score_trans.exec.history.actions import HistoryActions
from score_trans.models.common.errors import HistoryWriteConflict
from score_trans.models.common.messages import technical
from score_trans.models.convert.schemas import MusicXmlNotationOptions
from score_trans.models.history.entities import HistoryPage, working_musicxml_sha256
from score_trans.models.history.schemas import (
    BatchExpectedPage,
    BatchRenderStateUpdate,
    BatchSaveExpectation,
    BatchSavePage,
    BatchSaveRequest,
    PageUpdate,
    RenderPageOcrText,
)
from score_trans.models.provenance.schemas import TextAnchor
from score_trans.models.render.layout import A4LayoutRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.history.history_service import HistoryService


def _saved_page(page_id: int, text: str) -> BatchSavePage:
    return BatchSavePage(
        page_id=page_id,
        task_id="task-saved",
        musicxml_file_id="xml-saved",
        jianpu_text=text,
        ocr_text="ocr-saved",
        text_attachments=[],
        svg_file_id="svg-saved",
        overlay_file_id="overlay-saved",
        source_map_file_id="source-map-saved",
        text_hash="hash-saved",
        text_anchors=[],
        text_anchor_baseline_text=f"baseline-{text}",
        text_anchor_baseline_anchors=[
            TextAnchor(
                source_id="s1:i1",
                start_utf16=0,
                end_utf16=1,
                role="note",
            )
        ],
        status="completed",
        error_message=[],
        omr_file_id="omr-saved",
        original_musicxml="<original/>",
        working_musicxml="<working/>",
        deleted_source_ids=["s1:i1"],
    )


def _save_request(batch, *, source: str = "save") -> BatchSaveRequest:
    return BatchSaveRequest(
        jianpu_text="batch-saved",
        source=source,
        pages=[
            _saved_page(page.id, f"page-{index}-saved")
            for index, page in enumerate(batch.pages)
        ],
        render_page_file_ids=["render-1"],
        render_page_ocr_texts=[RenderPageOcrText(page_index=0, ocr_text="render-ocr")],
        render_output_stale=False,
        render_layout_key="layout-saved",
        render_layout_override=A4LayoutRequest(
            jianpu_content_scale_percent=81,
            jianpu_margin_left_mm=14.5,
            jianpu_title_size_percent=120,
        ),
    )


def test_save_all_migrates_v14_without_notation_options(tmp_path: Path) -> None:
    db_path = tmp_path / "history.db"
    batch = HistoryService(db_path).create_batch(
        [HistoryPage(jianpu_text="kept |", working_musicxml="<working/>")],
        jianpu_text="kept batch",
    )
    page_id = batch.pages[0].id
    # Early v14 app builds wrote the pending-page column, but no notation options.
    with sqlite3.connect(db_path) as conn:
        conn.execute("ALTER TABLE history_page DROP COLUMN notation_options")
        conn.execute(
            "UPDATE history_batch SET pending_jianpu_page_ids = ?", (f"[{page_id}]",)
        )
        conn.execute("PRAGMA user_version = 14")

    service = HistoryService(db_path)
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    request = _save_request(batch)
    request.pages[0].notation_options = MusicXmlNotationOptions(target_key="G")

    with TestClient(app) as client:
        before = client.get(f"/history/{batch.id}").json()
        assert before["jianpu_text"] == "kept batch"
        assert before["pages"][0]["working_musicxml"] == "<working/>"
        assert before["pending_jianpu_page_ids"] == [page_id]
        saved = client.patch(
            f"/history/{batch.id}/save-all", json=request.model_dump(mode="json")
        )
        assert saved.status_code == 200
        assert saved.json()["pages"][0]["notation_options"]["target_key"] == "G"
        assert saved.json()["pending_jianpu_page_ids"] == [page_id]

    backup = db_path.with_suffix(".v14.bak")
    assert backup.is_file()
    with sqlite3.connect(backup) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 14
        assert (
            conn.execute(
                "SELECT jianpu_text FROM history_page WHERE id = ?", (page_id,)
            ).fetchone()[0]
            == "kept |"
        )


def test_save_batch_persists_complete_snapshot_and_snapshot_record(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(input_file_name="a.png"), HistoryPage(input_file_name="b.png")],
        jianpu_text="batch-old",
    )
    actions = HistoryActions(service)

    saved = actions.save_batch(batch.id, _save_request(batch, source="reset"))

    assert saved.jianpu_text == "batch-saved"
    assert [page.jianpu_text for page in saved.pages] == [
        "page-0-saved",
        "page-1-saved",
    ]
    assert saved.pages[1].ocr_text == "ocr-saved"
    assert saved.pages[1].deleted_source_ids == ["s1:i1"]
    assert saved.pages[1].text_anchor_baseline_text == "baseline-page-1-saved"
    assert saved.pages[1].text_anchor_baseline_anchors[0].source_id == "s1:i1"
    assert saved.render_page_file_ids == ["render-1"]
    assert saved.render_page_ocr_texts[0].ocr_text == "render-ocr"
    assert saved.render_output_stale is False
    assert saved.render_layout_key == "layout-saved"
    assert saved.render_layout_override is not None
    assert saved.render_layout_override.jianpu_content_scale_percent == 81
    assert saved.render_layout_override.jianpu_margin_left_mm == 14.5
    assert saved.render_layout_override.jianpu_title_size_percent == 120
    snapshots = actions.list_jianpu_snapshots(batch.id)
    assert [(item.jianpu_text, item.source) for item in snapshots] == [
        ("batch-saved", "reset")
    ]


def test_automatic_batch_save_is_atomic_and_checks_late_edits(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [
            HistoryPage(status="processing", task_id="first"),
            HistoryPage(status="processing", task_id="second"),
        ],
        jianpu_text="original",
    )
    actions = HistoryActions(service)
    expected = BatchSaveExpectation(
        jianpu_text=batch.jianpu_text,
        pages=[
            BatchExpectedPage(
                page_id=page.id,
                task_id=page.task_id,
                status=page.status,
                jianpu_text=page.jianpu_text,
                musicxml_file_id=page.musicxml_file_id,
                working_musicxml_sha256=working_musicxml_sha256(page.working_musicxml),
                text_hash=page.text_hash,
                source_rotation=page.source_rotation,
            )
            for page in batch.pages
        ],
    )
    request = BatchSaveRequest(
        **{
            **_save_request(batch).model_dump(),
            "source": "auto",
            "expected": expected,
            "pending_jianpu_page_ids": [batch.pages[1].id],
        },
    )
    request.pages[1].notation_options = MusicXmlNotationOptions(
        target_key="G", polyphony_mode="preserve"
    )
    service.update_batch_jianpu_text(batch.id, "edited later")
    with pytest.raises(HistoryWriteConflict):
        actions.save_batch(batch.id, request)
    current = actions.get_history(batch.id)
    assert current.jianpu_text == "edited later"
    assert [page.task_id for page in current.pages] == ["first", "second"]
    updated = actions.save_batch(
        batch.id,
        request.model_copy(
            update={
                "expected": expected.model_copy(update={"jianpu_text": "edited later"}),
            }
        ),
    )
    assert updated.jianpu_text == "batch-saved"
    assert all(page.completed_at for page in updated.pages)
    assert actions.list_jianpu_snapshots(batch.id) == []
    reopened = HistoryActions(HistoryService(tmp_path / "history.db")).get_history(
        batch.id
    )
    assert reopened.pending_jianpu_page_ids == [updated.pages[1].id]
    assert reopened.pages[1].jianpu_text == "page-1-saved"
    assert reopened.pages[1].notation_options == request.pages[1].notation_options
    actions.update_history_page(
        reopened.pages[1].id,
        PageUpdate(
            status="failed", error_message=[technical("issue.operation", "OMR 失败")]
        ),
    )
    failed = actions.get_history_page(reopened.pages[1].id)
    assert failed.jianpu_text == reopened.pages[1].jianpu_text
    assert failed.working_musicxml == reopened.pages[1].working_musicxml
    assert (
        failed.text_anchor_baseline_anchors
        == reopened.pages[1].text_anchor_baseline_anchors
    )


def test_slim_restore_and_batch_save_preserve_other_pages_musicxml(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [
            HistoryPage(
                input_file_name="a.png",
                original_musicxml="<original-a/>",
                working_musicxml="<original-a/>",
            ),
            HistoryPage(
                input_file_name="b.png",
                original_musicxml="<original-b/>",
                working_musicxml="<corrected-b/>",
            ),
        ]
    )
    actions = HistoryActions(service)
    slim = actions.get_history(batch.id, include_musicxml=False)
    loaded_a = actions.get_history_page(slim.pages[0].id)
    assert slim.pages[1].original_musicxml == slim.pages[1].working_musicxml == ""

    request = _save_request(batch).model_dump()
    request["pages"][0]["original_musicxml"] = loaded_a.original_musicxml
    request["pages"][0]["working_musicxml"] = "<corrected-a/>"
    del request["pages"][1]["original_musicxml"]
    request["pages"][1]["working_musicxml"] = ""  # A client using the old contract.
    actions.save_batch(batch.id, BatchSaveRequest.model_validate(request))

    assert (
        actions.get_history_page(slim.pages[0].id).working_musicxml == "<corrected-a/>"
    )
    loaded_b = actions.get_history_page(slim.pages[1].id)
    assert loaded_b.original_musicxml == "<original-b/>"
    assert loaded_b.working_musicxml == "<corrected-b/>"


@pytest.mark.parametrize(
    ("saved_candidates", "working", "use_original"),
    [
        ({}, "", True),
        ({"s1:i1": "NOTEHEAD_VOID"}, "", False),
        ({"s1:i1": "NOTEHEAD_VOID"}, "<score-partwise corrected='yes'/>", False),
    ],
)
def test_history_page_restores_cleared_musicxml_from_original_mxl(
    tmp_path: Path, saved_candidates: dict[str, str], working: str, use_original: bool
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    original = "<score-partwise version='4.0'/>"
    path = tmp_path / "recognized.mxl"
    with ZipFile(path, "w") as archive:
        archive.writestr("score.musicxml", original)
    file_id = uploads.register(path)
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [
            HistoryPage(input_file_name="a.png"),
            HistoryPage(
                input_file_name="b.png",
                omr_file_id="omr-b",
                musicxml_file_id=file_id,
                working_musicxml=working,
                recognition_candidate_selections=saved_candidates,
            ),
        ]
    )
    actions = HistoryActions(service, uploads)
    restored_b = actions.get_history_page(batch.pages[1].id)
    assert restored_b.original_musicxml == original
    assert restored_b.working_musicxml == (original if use_original else working)
    assert restored_b.recognition_candidate_selections == saved_candidates
    assert service.get_page(restored_b.id).original_musicxml == original

    uploads.get_path(file_id).unlink()
    assert actions.get_history_page(restored_b.id) == restored_b


@pytest.mark.parametrize("missing", [True, False])
def test_history_page_returns_when_original_file_cannot_be_read(
    tmp_path: Path, missing: bool
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    path = tmp_path / "unreadable.mxl"
    path.write_bytes(b"not a zip archive")
    file_id = uploads.register(path)
    if missing:
        uploads.get_path(file_id).unlink()
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(omr_file_id="omr", musicxml_file_id=file_id)]
    )
    page = HistoryActions(service, uploads).get_history_page(batch.pages[0].id)

    assert page.original_musicxml == page.working_musicxml == ""


def test_save_batch_rejects_foreign_page_without_partial_write(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    first = service.create_batch(
        [HistoryPage(input_file_name="a.png")], jianpu_text="first"
    )
    second = service.create_batch(
        [HistoryPage(input_file_name="b.png")], jianpu_text="second"
    )
    request = _save_request(first)
    request.pages = [_saved_page(second.pages[0].id, "foreign")]

    with pytest.raises(ValueError, match="pages.*batch"):
        HistoryActions(service).save_batch(first.id, request)

    unchanged = service.get_batch(first.id)
    assert unchanged is not None
    assert unchanged.jianpu_text == "first"
    assert unchanged.pages[0].jianpu_text == ""
    assert service.list_snapshots(first.id) == []


def test_save_batch_requires_each_batch_page_exactly_once(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(input_file_name="a.png"), HistoryPage(input_file_name="b.png")]
    )
    actions = HistoryActions(service)

    missing = _save_request(batch)
    missing.pages = missing.pages[:1]
    with pytest.raises(ValueError, match="exactly"):
        actions.save_batch(batch.id, missing)

    duplicate = _save_request(batch)
    duplicate.pages[1] = duplicate.pages[0]
    with pytest.raises(ValueError, match="duplicate"):
        actions.save_batch(batch.id, duplicate)


def test_save_batch_rolls_back_page_batch_and_snapshot_on_write_failure(
    tmp_path,
) -> None:
    class FailingHistoryDao(HistoryDao):
        def _push_snapshot_locked(self, conn, batch_id, jianpu_text, source):
            super()._push_snapshot_locked(conn, batch_id, jianpu_text, source)
            raise RuntimeError("injected failure")

    dao = FailingHistoryDao(tmp_path / "history.db")
    service = HistoryService(dao=dao)
    batch = service.create_batch(
        [HistoryPage(input_file_name="a.png")], jianpu_text="old"
    )

    with pytest.raises(RuntimeError, match="injected failure"):
        HistoryActions(service).save_batch(batch.id, _save_request(batch))

    unchanged = service.get_batch(batch.id)
    assert unchanged is not None
    assert unchanged.jianpu_text == "old"
    assert unchanged.pages[0].jianpu_text == ""
    assert service.list_snapshots(batch.id) == []


def test_update_render_state_writes_files_ocr_layout_and_stale_together(
    tmp_path,
) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch([HistoryPage(input_file_name="a.png")])
    actions = HistoryActions(service)

    updated = actions.update_batch_render_state(
        batch.id,
        BatchRenderStateUpdate(
            render_page_file_ids=["render-1", "render-2"],
            render_page_ocr_texts=[
                RenderPageOcrText(page_index=0, ocr_text="first"),
                RenderPageOcrText(page_index=1, ocr_text="second"),
            ],
            render_output_stale=False,
            render_layout_key="layout-1",
        ),
    )

    assert updated.render_page_file_ids == ["render-1", "render-2"]
    assert [item.ocr_text for item in updated.render_page_ocr_texts] == [
        "first",
        "second",
    ]
    assert updated.render_output_stale is False
    assert updated.render_layout_key == "layout-1"
    assert "pages" not in updated.model_dump()


def test_background_render_cannot_replace_newer_history_state(tmp_path: Path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(jianpu_text="1 2 |")], jianpu_text="1 2 |"
    )
    app = create_app(auth_disabled=True)
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "cache"))
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(
        service=service, uploads=uploads
    )
    client = TestClient(app)
    url = f"/history/{batch.id}"
    revision = client.get(url, params={"include_musicxml": False}).json()[
        "render_state_revision"
    ]
    request = {
        "expected_render_state_revision": revision,
        "render_page_file_ids": ["preview"],
        "render_page_ocr_texts": [],
        "render_output_stale": False,
        "render_layout_key": "layout",
    }
    assert client.patch(f"{url}/render-state", json=request).status_code == 200
    service.update_batch_jianpu_text(batch.id, "3 4 |")
    response = client.patch(
        f"{url}/render-state", json={**request, "render_page_file_ids": ["old"]}
    )
    assert response.json()["code"] == "history_write_conflict"
    current = client.get(url).json()
    assert current["jianpu_text"] == "3 4 |"
    assert "old" not in current["render_page_file_ids"]


def test_automatic_save_rejects_a_newer_working_musicxml(tmp_path: Path) -> None:
    score = "1=C\n4/4\n1 2 3 4 |"
    old_xml = (
        "<score-partwise><movement-title>Original</movement-title></score-partwise>"
    )
    corrected_xml = (
        "<score-partwise><movement-title>Corrected</movement-title></score-partwise>"
    )
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [
            HistoryPage(
                status="transcription_pending",
                jianpu_text=score,
                working_musicxml=old_xml,
                text_hash="same-score",
                musicxml_file_id="same-file",
            )
        ],
        jianpu_text=score,
        render_output_stale=True,
    )
    page = batch.pages[0]
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    url = f"/history/{batch.id}"
    before = client.get(url).json()["pages"][0]
    assert before["working_musicxml_sha256"] == working_musicxml_sha256(old_xml)
    compact = client.get(url, params={"include_musicxml": False}).json()
    assert compact["pages"][0]["working_musicxml_sha256"] is None
    expected = BatchExpectedPage.model_validate({**before, "page_id": page.id})
    output = _saved_page(page.id, score)
    output.task_id = ""
    output.working_musicxml = old_xml
    request = BatchSaveRequest(
        source="auto",
        expected=BatchSaveExpectation(jianpu_text=score, pages=[expected]),
        jianpu_text=score,
        pages=[output],
        render_page_file_ids=[],
        render_page_ocr_texts=[],
        render_output_stale=True,
        render_layout_key="",
    )

    correction = client.patch(
        f"/history/pages/{page.id}", json={"working_musicxml": corrected_xml}
    )
    assert correction.status_code == 200
    corrected = correction.json()
    assert corrected["text_hash"] == before["text_hash"]
    assert corrected["working_musicxml_sha256"] == working_musicxml_sha256(
        corrected_xml
    )
    rejected = client.patch(f"{url}/save-all", json=request.model_dump(mode="json"))
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "history_write_conflict"
    reopened = client.get(url).json()["pages"][0]
    assert reopened["working_musicxml"] == corrected_xml
    assert reopened["status"] == "transcription_pending"

    expected.working_musicxml_sha256 = reopened["working_musicxml_sha256"]
    output.working_musicxml = corrected_xml
    fresh = client.patch(f"{url}/save-all", json=request.model_dump(mode="json"))
    assert fresh.status_code == 200
    assert fresh.json()["pages"][0]["working_musicxml"] == corrected_xml


def test_saved_untranscribed_page_is_waiting_without_a_final_render(
    tmp_path: Path,
) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(task_id="omr-finished", status="processing")]
    )
    page = _saved_page(batch.pages[0].id, "1 2 3 4 |")
    page.status = "transcription_pending"
    page.task_id = ""
    request = BatchSaveRequest(
        source="auto",
        jianpu_text="",
        pages=[page],
        expected=BatchSaveExpectation(
            jianpu_text="",
            pages=[
                BatchExpectedPage(
                    page_id=page.page_id,
                    task_id="omr-finished",
                    text_hash="",
                    jianpu_text="",
                    musicxml_file_id="",
                    working_musicxml_sha256=working_musicxml_sha256(""),
                    status="processing",
                    source_rotation=0,
                ),
            ],
        ),
        render_page_file_ids=[],
        render_page_ocr_texts=[],
        render_output_stale=True,
        render_layout_key="",
    )
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    url = f"/history/{batch.id}"
    response = client.patch(f"{url}/save-all", json=request.model_dump(mode="json"))
    assert response.status_code == 200
    reopened = client.get(url).json()
    assert reopened["status"] == "waiting"
    assert reopened["render_page_file_ids"] == []
    assert reopened["pages"][0]["svg_file_id"] == "svg-saved"
    assert reopened["pages"][0]["working_musicxml"] == "<working/>"
    assert reopened["pages"][0]["status"] == "transcription_pending"


@pytest.mark.parametrize("route", ["save-all", "jianpu-text"])
def test_saving_a_cleared_page_preserves_it_for_transcription_retry(
    tmp_path: Path, route: str
) -> None:
    service = HistoryService(tmp_path / "history.db")
    before = '// @page 1 name="first.png"\r\n7 6 5 4 |\r\n// @page 2\r\n'
    cleared = '// @page 1 name="first.png"\n\n// @page 2\n'
    batch = service.create_batch(
        [HistoryPage(status="transcription_pending") for _ in range(2)],
        jianpu_text=before,
    )
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    base_url = f"/history/{batch.id}"
    body: dict[str, object] = {"jianpu_text": cleared, "source": "save"}
    if route == "save-all":
        pages = [_saved_page(page.id, "1 2 3 4 |") for page in batch.pages]
        for page in pages:
            page.status = "transcription_pending"
            page.task_id = ""
        body = BatchSaveRequest(
            jianpu_text=cleared,
            pages=pages,
            pending_jianpu_page_ids=[],
            render_page_file_ids=[],
            render_page_ocr_texts=[],
            render_output_stale=True,
            render_layout_key="",
        ).model_dump(mode="json")

    for _ in range(2):
        assert client.patch(f"{base_url}/{route}", json=body).status_code == 200
        reopened = client.get(base_url).json()
        assert reopened["jianpu_text"] == cleared
        assert reopened["pending_jianpu_page_ids"] == [batch.pages[0].id]


def test_fresh_render_state_requires_files_and_unique_ocr_indexes() -> None:
    with pytest.raises(ValueError, match="render_page_file_ids"):
        BatchRenderStateUpdate(
            render_page_file_ids=[],
            render_page_ocr_texts=[],
            render_output_stale=False,
            render_layout_key="",
        )

    with pytest.raises(ValueError, match="page_index"):
        BatchRenderStateUpdate(
            render_page_file_ids=["render-1"],
            render_page_ocr_texts=[
                RenderPageOcrText(page_index=0, ocr_text="first"),
                RenderPageOcrText(page_index=0, ocr_text="duplicate"),
            ],
            render_output_stale=True,
            render_layout_key="",
        )


def test_render_state_updates_and_clears_layout_override(tmp_path) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch(
        [HistoryPage(input_file_name="a.png")],
        render_page_file_ids=["render-old"],
    )
    actions = HistoryActions(service)
    override = A4LayoutRequest(
        jianpu_content_scale_percent=79,
        jianpu_lyric_size_percent=115,
        jianpu_measures_per_system=8,
    )

    updated = actions.update_batch_render_state(
        batch.id,
        BatchRenderStateUpdate(
            render_page_file_ids=["render-new"],
            render_page_ocr_texts=[],
            render_output_stale=False,
            render_layout_key="layout-new",
            render_layout_override=override,
        ),
    )

    assert updated.render_layout_override == override
    assert service.get_batch(batch.id).render_layout_override == override

    cleared = actions.update_batch_render_state(
        batch.id,
        BatchRenderStateUpdate(
            render_page_file_ids=["render-global"],
            render_page_ocr_texts=[],
            render_output_stale=False,
            render_layout_key="layout-global",
            render_layout_override=None,
        ),
    )
    assert cleared.render_layout_override is None
    assert service.get_batch(batch.id).render_layout_override is None
