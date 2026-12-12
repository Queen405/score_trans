from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import (
    get_history_actions,
)
from score_trans.exec.history.actions import HistoryActions
from score_trans.models.history.entities import HistoryPage
from score_trans.models.history.schemas import PageUpdate
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.history.history_service import HistoryService


def test_history_page_schema_persists_ocr_text() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "ocr_text" in schemas["PageCreate"]["properties"]
    assert "ocr_text" in schemas["PageUpdate"]["properties"]
    assert "ocr_text" in schemas["PageResponse"]["properties"]
    assert "text_attachments" in schemas["PageCreate"]["properties"]
    assert "text_attachments" in schemas["PageUpdate"]["properties"]
    assert "text_attachments" in schemas["PageResponse"]["properties"]
    assert "task_id" in schemas["PageCreate"]["properties"]
    assert "task_id" in schemas["PageUpdate"]["properties"]
    assert "task_id" in schemas["PageResponse"]["properties"]


def test_history_page_schema_exposes_optional_anchor_baseline_requests() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    fields = {"text_anchor_baseline_text", "text_anchor_baseline_anchors"}

    for schema_name in ("PageCreate", "PageUpdate", "BatchSavePage"):
        schema = schemas[schema_name]
        assert fields <= schema["properties"].keys()
        assert fields.isdisjoint(schema.get("required", []))

    response = schemas["PageResponse"]
    assert fields <= response["properties"].keys()
    assert response["properties"]["text_anchor_baseline_text"].get("type") == "string"


def test_legacy_page_update_refreshes_anchor_baseline_from_current_fields(
    tmp_path: Path,
) -> None:
    service = HistoryService(tmp_path / "history.db")
    batch = service.create_batch([HistoryPage(input_file_name="score.png")])
    actions = HistoryActions(service)
    anchor = {
        "source_id": "s1:i1",
        "start_utf16": 0,
        "end_utf16": 1,
        "role": "note",
        "valid": True,
    }

    updated = actions.update_history_page(
        batch.pages[0].id,
        PageUpdate(jianpu_text="1 |", text_anchors=[anchor]),
    )

    assert updated.text_anchor_baseline_text == "1 |"
    assert updated.text_anchor_baseline_anchors[0].source_id == "s1:i1"


def test_history_batch_schema_persists_batch_jianpu_text() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "jianpu_text" in schemas["BatchCreateRequest"]["properties"]
    assert "jianpu_text" in schemas["BatchResponse"]["properties"]
    assert "jianpu_text" in schemas["BatchJianpuTextUpdate"]["properties"]
    for schema_name in (
        "BatchCreateRequest",
        "BatchResponse",
        "BatchRenderStateUpdate",
        "BatchRenderStateResponse",
        "BatchSaveRequest",
    ):
        assert "render_layout_override" in schemas[schema_name]["properties"]


def test_history_api_accepts_unrecognized_pages_as_completed_batch(
    tmp_path: Path,
) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    response = client.post(
        "/history",
        json={
            "jianpu_text": "// @page 1 start=auto\n1 2 |\n// @page 2 start=auto",
            "pages": [
                {
                    "input_file_name": "recognized.png",
                    "input_file_id": "input-1",
                    "jianpu_text": "1 2 |",
                    "status": "completed",
                },
                {
                    "input_file_name": "unrecognized.png",
                    "input_file_id": "input-2",
                    "status": "unrecognized",
                },
            ],
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["page_count"] == 2
    assert [page["status"] for page in payload["pages"]] == [
        "completed",
        "unrecognized",
    ]


def test_history_list_returns_last_completed_at(tmp_path: Path) -> None:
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
                }
            ]
        },
    ).json()
    page_id = created["pages"][0]["id"]
    completed = client.patch(
        f"/history/pages/{page_id}",
        json={"status": "completed"},
    )

    assert completed.status_code == 200
    completed_page = service.get_page(page_id)
    assert completed_page is not None
    completed_at = completed_page.completed_at
    assert completed_at

    response = client.get("/history")

    assert response.status_code == 200
    assert response.json()[0]["last_completed_at"] == completed_at


def test_manual_jianpu_history_saves_continuous_musicxml_and_retries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    app = create_app()
    db_path = tmp_path / "history.db"
    actions = HistoryActions(HistoryService(db_path), uploads)
    app.dependency_overrides[get_history_actions] = lambda: actions
    client = TestClient(app, raise_server_exceptions=False)
    draft_id = str(uuid4())
    text = (
        '// @page 1\n// @part 1 name="Melody"\ntitle=Draft Score\n1=C\n4/4\n'
        '1 2 3 4 |\n// @part 2 name="Bass"\n1, 2, 3, 4, |\n'
        '// @page 2\n// @part 1 name="Melody"\n5 6 7 1\' |\n'
        '// @part 2 name="Bass"\n5, 6, 7, 1 |'
    )
    request = {"manual_jianpu_id": draft_id, "pages": [{"input_file_name": "Untitled"}]}

    created = client.post("/history", json={**request, "jianpu_text": text})
    assert created.status_code == 201, created.text
    batch = created.json()
    batch_url = f"/history/{batch['id']}"
    (first_page,) = batch["pages"]
    assert batch["manual_jianpu_id"] == draft_id
    assert first_page["input_file_name"] == "Draft Score"
    assert first_page["input_file_id"] == ""
    assert batch["jianpu_text"] == first_page["jianpu_text"] == text
    xml = first_page["working_musicxml"]
    root = ElementTree.fromstring(xml)
    assert root.findtext("work/work-title") == "Draft Score"
    assert len(root.findall("part")) == 2
    assert [len(part.findall("measure")) for part in root.findall("part")] == [2, 2]
    notes = root.findall("part/measure/note")
    assert [note.findtext("pitch/step") for note in notes[:8]] == list("CDEFGABC")
    assert len({note.findtext("duration") for note in notes}) == 1
    xml_path = uploads.get_path(first_page["musicxml_file_id"])
    assert xml_path is not None and xml_path.read_text(encoding="utf-8") == xml

    retry = client.post("/history", json={**request, "jianpu_text": text})
    assert retry.json()["id"] == batch["id"]
    assert client.get("/history/count").json() == 1
    assert client.get(f"{batch_url}/jianpu-snapshots").json()[0]["jianpu_text"] == text

    update = {
        "pages": [{**first_page, "page_id": first_page["id"]}],
        "render_page_file_ids": [],
        "render_page_ocr_texts": [],
        "render_output_stale": True,
        "render_layout_key": "",
    }
    edited_text = text.replace("5 6 7 1'", "6 6 7 1'")

    def fail_register(_path: Path) -> str:
        raise OSError("cannot write MusicXML")

    with monkeypatch.context() as patch:
        patch.setattr(uploads, "register", fail_register)
        failed_write = client.patch(
            f"{batch_url}/save-all", json={**update, "jianpu_text": edited_text}
        )
    assert failed_write.status_code == 500
    persisted = client.get(batch_url).json()
    assert persisted["jianpu_text"] == text
    assert persisted["pages"][0]["musicxml_file_id"] == first_page["musicxml_file_id"]
    assert not list(uploads.base_dir.glob("*.musicxml"))

    edited = client.patch(
        f"{batch_url}/save-all", json={**update, "jianpu_text": edited_text}
    )
    assert edited.status_code == 200, edited.text
    (updated_page,) = edited.json()["pages"]
    assert updated_page["id"] == first_page["id"]
    assert updated_page["musicxml_file_id"] != first_page["musicxml_file_id"]
    assert updated_page["original_musicxml"] == xml
    root = ElementTree.fromstring(updated_page["working_musicxml"])
    assert root.findtext("part/measure[@number='2']/note/pitch/step") == "A"
    reopened = HistoryService(db_path).get_batch(batch["id"])
    assert reopened is not None
    assert reopened.manual_jianpu_id == draft_id
    assert reopened.jianpu_text == edited_text
    assert reopened.pages[0].jianpu_text == edited_text
    assert reopened.pages[0].working_musicxml == updated_page["working_musicxml"]


def test_manual_jianpu_saves_unparseable_source_and_regenerates_musicxml(
    tmp_path: Path,
) -> None:
    app = create_app()
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    db_path = tmp_path / "history.db"
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(
        HistoryService(db_path), uploads
    )
    client = TestClient(app)
    invalid = "830b56f3893eeb17f1f15d523ca0417db42d1d3f"
    created = client.post(
        "/history",
        json={
            "manual_jianpu_id": str(uuid4()),
            "jianpu_text": invalid,
            "pages": [{"input_file_name": "Untitled"}],
        },
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    batch_url = f"/history/{batch['id']}"
    (page,) = batch["pages"]
    assert client.get(batch_url).json()["jianpu_text"] == page["jianpu_text"] == invalid
    assert page["musicxml_file_id"] == page["working_musicxml"] == ""
    assert client.get("/history").json()[0]["source_types"] == ["jianpu"]

    def save(text: str, previous_page: dict) -> dict:
        response = client.patch(
            f"{batch_url}/save-all",
            json={
                "jianpu_text": text,
                "pages": [{**previous_page, "page_id": page["id"]}],
                "render_page_file_ids": [],
                "render_page_ocr_texts": [],
                "render_output_stale": True,
                "render_layout_key": "",
            },
        )
        assert response.status_code == 200, response.text
        saved = client.get(batch_url).json()
        assert saved["jianpu_text"] == saved["pages"][0]["jianpu_text"] == text
        return saved["pages"][0]

    valid = "1=C\n4/4\n1 2 3 4 |"
    repaired = save(valid, page)
    original_xml = repaired["original_musicxml"]
    assert original_xml == repaired["working_musicxml"] != ""
    assert uploads.get_path(repaired["musicxml_file_id"]) is not None
    assert client.get("/history").json()[0]["source_types"] == ["xml"]

    for text in (invalid, "title=Empty", "// only a comment", ""):
        repaired = save(text, repaired)
        assert repaired["musicxml_file_id"] == repaired["working_musicxml"] == ""
        assert repaired["original_musicxml"] == original_xml
    assert client.get("/history/count").json() == 1
    assert client.get(f"{batch_url}/jianpu-snapshots").json()[0]["jianpu_text"] == ""


def test_history_display_names_survive_page_order_and_score_save(
    tmp_path: Path,
) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)
    text = "1=C\n4/4\n1 2 3 4 |"
    batch = service.create_batch(
        [
            HistoryPage(
                input_file_name=f"page-{index}.png",
                input_file_id=f"page-{index}",
                source_document_name="source.pdf",
                jianpu_text=text,
            )
            for index in (1, 2)
        ],
        jianpu_text=text,
    )
    first, second = batch.pages
    batch_url = f"/history/{batch.id}"
    page_url = f"/history/pages/{first.id}"
    original = client.get(batch_url).json()

    renamed = client.patch(f"{page_url}/name", json={"display_name": "  副歌  "})
    assert renamed.status_code == 200 and renamed.json() == {"display_name": "副歌"}
    (summary,) = client.get("/history").json()
    assert summary["display_name"] == "page-1.png"
    assert summary["first_file_name"] == "page-1.png"
    assert summary["source_types"] == ["pdf"]

    renamed = client.patch(f"{batch_url}/name", json={"display_name": "钢琴练习"})
    assert renamed.status_code == 200
    detail = client.get(batch_url).json()
    assert detail["render_state_revision"] == original["render_state_revision"]
    assert detail["pages"][0]["source_document_name"] == "source.pdf"
    assert detail["pages"][0]["input_file_name"] == "page-1.png"
    assert detail["pages"][0]["display_name"] == "副歌"
    assert detail["pages"][1]["display_name"] is None

    reordered = client.patch(
        f"{batch_url}/page-order",
        json={
            "jianpu_text": text,
            "pages": [
                {"page_id": page.id, "jianpu_text": text} for page in (second, first)
            ],
        },
    )
    assert reordered.status_code == 200, reordered.text
    pages = reordered.json()["pages"]
    assert [(page["id"], page["display_name"]) for page in pages] == [
        (second.id, None),
        (first.id, "副歌"),
    ]

    saved = client.patch(
        f"{batch_url}/save-all",
        json={
            "jianpu_text": text + "\n5 6 7 1' |",
            "pages": [
                {**page, "page_id": page["id"], "display_name": None} for page in pages
            ],
            "render_page_file_ids": [],
            "render_page_ocr_texts": [],
            "render_output_stale": True,
            "render_layout_key": "",
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["display_name"] == "钢琴练习"
    assert saved.json()["pages"][1]["display_name"] == "副歌"

    assert client.patch(f"{batch_url}/name", json={"display_name": None}).json() == {
        "display_name": "page-2.png"
    }
    assert client.patch(f"{page_url}/name", json={"display_name": "  "}).json() == {
        "display_name": None
    }
    assert client.get("/history").json()[0]["first_file_name"] == "page-2.png"
    assert client.get(page_url).json()["input_file_name"] == "page-1.png"
    for missing_url in ("/history/pages/999/name", "/history/999/name"):
        assert (
            client.patch(missing_url, json={"display_name": "Missing"}).status_code
            == 404
        )


def test_history_numbered_batch_names_return_the_actual_saved_name(
    tmp_path: Path,
) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    def create(filename: str) -> dict:
        response = client.post(
            "/history", json={"pages": [{"input_file_name": filename}]}
        )
        assert response.status_code == 201, response.text
        return response.json()

    first = create("练习.png")
    second = create("练习.png")
    third = create("other.png")
    assert first["display_name"] == "练习.png"
    assert second["display_name"] == "练习.png (2)"
    assert second["pages"][0]["input_file_name"] == "练习.png"

    third_url = f"/history/{third['id']}/name"
    assert client.patch(third_url, json={"display_name": " 练习.png (2) "}).json() == {
        "display_name": "练习.png (3)"
    }
    assert client.patch(third_url, json={"display_name": "练习.png (3)"}).json() == {
        "display_name": "练习.png (3)"
    }
    assert client.get("/history").json()[0]["display_name"] == "练习.png (3)"


def test_history_list_classifies_batch_sources(tmp_path: Path) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    image = service.create_batch(
        [
            HistoryPage(input_file_name="scan.TIF", musicxml_file_id="recognized-xml"),
            HistoryPage(input_file_name="scan-2.TIFF"),
        ]
    )
    imported = service.create_batch([HistoryPage(input_file_name="score.mXL")])
    manual = service.create_batch(
        [HistoryPage(input_file_name="Handwritten title")],
        manual_jianpu_id=str(uuid4()),
    )
    pdf = service.create_batch(
        [HistoryPage(input_file_name="page-1.png", source_document_name="score.PDF")]
    )
    mixed = service.create_batch(
        [
            HistoryPage(input_file_name="page.jpg"),
            HistoryPage(input_file_name="page.xml"),
            HistoryPage(input_file_name="page.txt"),
            HistoryPage(input_file_name="unknown"),
        ]
    )

    response = client.get("/history")
    assert response.status_code == 200
    sources = {row["id"]: row["source_types"] for row in response.json()}
    assert sources == {
        image.id: ["image"],
        imported.id: ["xml"],
        manual.id: ["jianpu"],
        pdf.id: ["pdf"],
        mixed.id: ["image", "xml", "jianpu"],
    }

    page = client.get("/history", params={"before_id": imported.id, "limit": 1})
    assert page.status_code == 200
    (summary,) = page.json()
    assert (summary["id"], summary["page_count"], summary["source_types"]) == (
        image.id,
        2,
        ["image"],
    )


def test_history_list_paginates_by_batch_id(tmp_path: Path) -> None:
    app = create_app()
    service = HistoryService(tmp_path / "history.db")
    app.dependency_overrides[get_history_actions] = lambda: HistoryActions(service)
    client = TestClient(app)

    def assert_count(expected: int) -> None:
        response = client.get("/history/count")
        assert response.status_code == 200
        assert response.json() == expected

    def create_batch() -> int:
        response = client.post(
            "/history", json={"pages": [{"input_file_name": "score.png"}]}
        )
        assert response.status_code == 201
        return response.json()["id"]

    assert_count(0)
    ids = [create_batch() for _ in range(45)][::-1]
    response = client.get("/history", params={"limit": 20})
    assert response.status_code == 200
    assert [batch["id"] for batch in response.json()] == ids[:20]
    assert_count(45)

    create_batch()
    assert_count(46)
    assert client.delete(f"/history/{ids[19]}").status_code == 200
    assert_count(45)

    second = client.get("/history", params={"limit": 20, "before_id": ids[19]})
    assert second.status_code == 200
    assert [batch["id"] for batch in second.json()] == ids[20:40]
    last = client.get("/history", params={"limit": 20, "before_id": ids[39]})
    assert last.status_code == 200
    assert [batch["id"] for batch in last.json()] == ids[40:]
    assert client.get("/history", params={"limit": 0}).status_code == 422
    assert client.delete("/history").status_code == 200
    assert_count(0)
