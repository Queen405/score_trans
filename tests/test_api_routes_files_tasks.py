import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import (
    get_file_actions,
    get_history_actions,
)
from score_trans.api.export.routes import export_midi
from score_trans.exec.export.actions import ExportActions
from score_trans.exec.files.actions import FileActions
from score_trans.exec.history.actions import HistoryActions
from score_trans.models.export.schemas import ExportMidiRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.history.history_service import HistoryService


def test_history_page_update_persists_rotated_input(tmp_path: Path) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    created = client.post(
        "/history",
        json={
            "pages": [
                {
                    "input_file_name": "score.png",
                    "input_file_id": "input-before",
                    "source_document_file_id": "source-pdf",
                    "source_document_name": "score.pdf",
                    "source_page_index": 1,
                    "source_rotation": 0,
                }
            ]
        },
    )
    page_id = created.json()["pages"][0]["id"]

    updated = client.patch(
        f"/history/pages/{page_id}",
        json={
            "input_file_name": "score-rotated.png",
            "input_file_id": "input-after",
            "source_rotation": 270,
        },
    )

    assert updated.status_code == 200
    page = updated.json()
    assert page["input_file_name"] == "score-rotated.png"
    assert page["input_file_id"] == "input-after"
    assert page["source_rotation"] == 270
    assert page["source_document_file_id"] == "source-pdf"
    assert page["source_document_name"] == "score.pdf"
    assert page["source_page_index"] == 1

    invalid = client.patch(
        f"/history/pages/{page_id}",
        json={"source_rotation": 45},
    )
    assert invalid.status_code == 422
    restored = service.get_page(page_id)
    assert restored is not None
    assert restored.source_rotation == 270


def test_batch_a4_schema_exposes_page_ranges_and_page_ocr_texts() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "source_pages" in schemas["BatchRenderRequest"]["properties"]
    assert "render_page_ocr_texts" in schemas["BatchRenderRequest"]["properties"]
    assert "measure_ranges" in schemas["RenderedSvgPage"]["properties"]
    assert "ocr_text" in schemas["RenderedSvgPage"]["properties"]
    assert "text_blocks" in schemas["RenderedSvgPage"]["properties"]
    assert "text_attachments" in schemas["BatchRenderPageRequest"]["properties"]
    assert "source_map_file_id" in schemas["BatchRenderPageRequest"]["properties"]
    assert "render_page_ocr_texts" in schemas["BatchCreateRequest"]["properties"]
    assert "render_page_ocr_texts" in schemas["BatchResponse"]["properties"]


def test_history_batch_jianpu_text_endpoint_updates_batch_only(tmp_path: Path) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    response = client.post(
        "/history",
        json={
            "jianpu_text": "1=C\n4/4\n1 2 |",
            "pages": [
                {
                    "input_file_name": "a.png",
                    "jianpu_text": "1=C\n4/4\n1 2 |",
                }
            ],
        },
    )
    assert response.status_code == 201
    batch_id = response.json()["id"]

    response = client.patch(
        f"/history/{batch_id}/jianpu-text",
        json={"jianpu_text": "1=C\n4/4\n3 4 |"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["jianpu_text"] == "1=C\n4/4\n3 4 |"
    assert payload["pages"][0]["jianpu_text"] == "1=C\n4/4\n1 2 |"


def test_history_endpoints_preserve_editor_comments_and_blank_lines(
    tmp_path: Path,
) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    raw_text = "1=C\n4/4\n// 用户注释\n\n1 2 3 4 | // 行尾注释"

    response = client.post(
        "/history",
        json={
            "jianpu_text": raw_text,
            "pages": [
                {
                    "input_file_name": "a.png",
                    "jianpu_text": raw_text,
                }
            ],
        },
    )

    assert response.status_code == 201
    payload = response.json()
    batch_id = payload["id"]
    page_id = payload["pages"][0]["id"]
    assert payload["jianpu_text"] == raw_text
    assert payload["pages"][0]["jianpu_text"] == raw_text

    updated_text = "1=C\n4/4\n1 2 3 4 |\n\n// 保存后的注释"
    response = client.patch(
        f"/history/{batch_id}/jianpu-text",
        json={"jianpu_text": updated_text},
    )
    assert response.status_code == 200
    assert response.json()["jianpu_text"] == updated_text

    response = client.patch(
        f"/history/pages/{page_id}",
        json={"jianpu_text": updated_text},
    )
    assert response.status_code == 200
    assert response.json()["jianpu_text"] == updated_text


def test_history_page_endpoint_returns_latest_page_and_404(tmp_path: Path) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    created = client.post(
        "/history",
        json={
            "pages": [
                {
                    "input_file_name": "score.png",
                    "status": "processing",
                    "error_message": "",
                }
            ]
        },
    ).json()
    page_id = created["pages"][0]["id"]
    client.patch(
        f"/history/pages/{page_id}",
        json={
            "status": "completed",
            "error_message": "",
        },
    )

    response = client.get(f"/history/pages/{page_id}")

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert client.get("/history/pages/404").status_code == 404


def test_tasks_batch_status_allows_vite_dev_origin() -> None:
    response = TestClient(create_app()).post(
        "/tasks/status",
        json={"task_ids": ["missing"]},
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_file_download_allows_local_dev_origin_on_any_port(tmp_path: Path) -> None:
    app = create_app()
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "page.png"
    source.write_bytes(b"png")
    file_id = uploads.register(source)
    app.dependency_overrides[get_file_actions] = lambda: FileActions(uploads=uploads)

    response = TestClient(app).get(
        f"/files/{file_id}",
        headers={"Origin": "http://localhost:58123"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:58123"


def test_pdf_page_preview_route_returns_rotated_png(tmp_path: Path) -> None:
    fitz = pytest.importorskip("fitz")
    app = create_app()
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    source = tmp_path / "score.pdf"
    with fitz.open() as doc:
        doc.new_page(width=200, height=400)
        doc.save(source)
    file_id = uploads.register(source)
    app.dependency_overrides[get_file_actions] = lambda: FileActions(uploads=uploads)

    response = TestClient(app).get(
        f"/files/{file_id}/pdf-page",
        params={"page_index": 0, "target_width": 320, "rotation": 90},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-image-width"] == "320"
    assert response.headers["x-image-height"] == "160"
    assert response.content.startswith(b"\x89PNG")
    assert (
        TestClient(app)
        .get(
            f"/files/{file_id}/pdf-page",
            params={"page_index": 0, "rotation": 45},
        )
        .status_code
        == 400
    )


def test_files_exist_route_returns_batch_existence(tmp_path: Path) -> None:
    app = create_app()
    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "page.png"
    source.write_bytes(b"png")
    file_id = uploads.register(source)
    app.dependency_overrides[get_file_actions] = lambda: FileActions(uploads=uploads)

    response = TestClient(app).post(
        "/files/exists",
        json={"file_ids": [file_id, "missing", ""]},
    )

    assert response.status_code == 200
    assert response.json() == {
        "files": {
            file_id: True,
            "missing": False,
            "": False,
        }
    }


def test_file_rotate_route_returns_a_rotated_copy(tmp_path: Path) -> None:
    from PIL import Image

    app = create_app()
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    source = tmp_path / "page.png"
    Image.new("RGB", (4, 2), "white").save(source)
    file_id = uploads.register(source)
    app.dependency_overrides[get_file_actions] = lambda: FileActions(uploads=uploads)

    response = TestClient(app).post(
        f"/files/{file_id}/rotate",
        json={"direction": "right"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "page.png"
    rotated_path = uploads.get_path(payload["file_id"])
    assert rotated_path is not None
    with Image.open(rotated_path) as rotated:
        assert rotated.size == (2, 4)


def test_export_midi_route_writes_and_registers_downloadable_file(tmp_path) -> None:
    import mido

    config = ToolConfig(work_dir=tmp_path / "work")
    uploads = UploadService(config)
    source = tmp_path / "score.musicxml"
    source.write_text(
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>Music</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>1</divisions>'
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        "<note><pitch><step>C</step><octave>4</octave></pitch>"
        "<duration>4</duration><type>whole</type></note></measure></part></score-partwise>",
        encoding="utf-8",
    )
    musicxml_id = uploads.register(source)
    response = asyncio.run(
        export_midi(
            req=ExportMidiRequest(musicxml_file_id=musicxml_id),
            actions=ExportActions(uploads=uploads),
        )
    )
    assert response.filename == "score.mid"
    output = uploads.get_path(response.file_id)
    assert output is not None
    midi = mido.MidiFile(output)
    assert any(message.type == "note_on" and message.note == 60 for message in midi)


def test_instrument_profile_catalog_uses_contextual_tremolo_labels() -> None:
    response = TestClient(create_app()).get("/notation/instrument-profiles")

    assert response.status_code == 200
    profiles = {profile["id"]: profile for profile in response.json()}
    assert set(profiles) == {"general", "erhu", "ruan", "guzheng"}
    assert all(mark["id"] != "tremolo" for mark in profiles["general"]["marks"])
    erhu_tremolo = next(
        mark for mark in profiles["erhu"]["marks"] if mark["id"] == "tremolo"
    )
    ruan_tremolo = next(
        mark for mark in profiles["ruan"]["marks"] if mark["id"] == "tremolo"
    )
    guzheng_tremolo = next(
        mark for mark in profiles["guzheng"]["marks"] if mark["id"] == "tremolo"
    )
    assert erhu_tremolo["name"] == "颤弓（抖弓）"
    assert ruan_tremolo["name"] == "轮指"
    assert guzheng_tremolo["name"] == "摇指"
    assert profiles["erhu"]["range_examples"][0]["syntax"].startswith("(^l)")
    guzheng_ids = {
        mark["id"]
        for mark in profiles["guzheng"]["marks"]
        if mark["id"]
        in {
            "tremolo",
            "guzheng-sweep-tremolo",
            "string-sweep",
            "natural-harmonic",
            "guzheng-double-tuo",
            "guzheng-double-mo",
            "arpeggio",
            "reverse-arpeggio",
            "guzheng-board-front-flower",
            "guzheng-on-beat-flower",
            "guzheng-ascending-scrape",
            "guzheng-descending-scrape",
            "guzheng-vibrato",
            "scoop",
            "plop",
            "guzheng-ornament-up-slide",
            "guzheng-ornament-down-slide",
            "continuous-slide",
        }
    }
    assert len(guzheng_ids) == 18
    ruan_marks = {
        mark["id"]: mark["name"]
        for mark in profiles["ruan"]["marks"]
        if mark["id"]
        in {
            "tremolo",
            "string-sweep",
            "natural-harmonic",
            "continuous-slide",
            "reverse-arpeggio",
            "arpeggio",
        }
    }
    assert ruan_marks == {
        "tremolo": "轮指",
        "string-sweep": "扫弦",
        "natural-harmonic": "泛音",
        "continuous-slide": "滑音",
        "reverse-arpeggio": "逆琶音",
        "arpeggio": "琶音",
    }
    assert (
        next(
            mark
            for mark in profiles["guzheng"]["marks"]
            if mark["id"] == "natural-harmonic"
        )["syntax"]
        == "^zr"
    )
    excluded_names = {
        "大指摇",
        "食指摇",
        "柱音",
        "游摇",
        "逗号",
        "句号",
        "分号",
        "大撮",
        "小撮",
        "分指双托",
        "三指轮",
        "四指轮",
        "重颤音",
        "回滑音",
        "点音",
        "按音",
        "左手大拇指按滑符号",
    }
    assert excluded_names.isdisjoint(
        mark["name"] for mark in profiles["guzheng"]["marks"]
    )


def test_batch_task_status_limit_and_missing_detail():
    client = TestClient(create_app())
    assert client.post("/tasks/status", json={"task_ids": []}).status_code == 422
    assert (
        client.post(
            "/tasks/status", json={"task_ids": [str(i) for i in range(201)]}
        ).status_code
        == 422
    )
    response = client.post("/tasks/status", json={"task_ids": ["missing"]})
    assert response.status_code == 200
    assert response.json() == {"statuses": [], "missing_task_ids": ["missing"]}
    assert client.get("/tasks/missing").status_code == 404
    assert client.get("/tasks/missing/stream").status_code == 404
