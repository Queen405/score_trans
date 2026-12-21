import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import (
    get_render_actions,
    get_settings_actions,
)
from score_trans.api.export.routes import export_midi
from score_trans.api.render.routes import render_jianpu_svg
from score_trans.api.settings.routes import clear_cache
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.render.actions import RenderActions
from score_trans.exec.settings.actions import SettingsActions
from score_trans.models.common.errors import RenderError
from score_trans.models.export.schemas import ExportResponse
from score_trans.models.render.schemas import (
    RenderJianpuSvgRequest,
    RenderJianpuSvgResponse,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.models.settings.schemas import CacheCleanupResponse
from score_trans.services.files.upload_service import UploadService
from score_trans.services.settings.settings_service import SettingsService


def test_render_routes_are_registered() -> None:
    paths = set(create_app().openapi()["paths"])

    assert "/render/final-output" in paths
    assert "/render/preserving-layout" in paths
    assert "/export/pdf" in paths
    assert "/export/midi" in paths
    assert "/syntax/validate" in paths
    assert "/history/pages/{page_id}" in paths
    assert "/files/{file_id}/rotate" in paths
    assert "/files/{file_id}/pdf-page" in paths
    assert "/tasks/{task_id}" in paths
    assert "/tasks/events" in paths
    assert "/tasks/status" in paths
    assert "/tasks/{task_id}/stream" not in paths


@pytest.mark.parametrize(
    ("header_attributes", "expected_gap"),
    [
        ("", None),
        (
            ' data-layout-header-bottom-y="7" data-layout-first-system-top-y="12"',
            {"header_bottom_y": 7, "first_system_top_y": 12},
        ),
        (
            ' data-layout-header-bottom-y="nan" data-layout-first-system-top-y="12"',
            None,
        ),
    ],
)
def test_render_page_navigation_builds_and_reuses_cached_metadata(
    tmp_path: Path,
    header_attributes: str,
    expected_gap: dict[str, int] | None,
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    svg = tmp_path / "page.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" data-playback-version="1"'
        ' data-playback-start-tick="0" data-playback-end-tick="480"'
        ' data-playback-ppq="480" data-layout-drawing="0 10 300 400"'
        ' data-layout-margin-y="15" data-layout-footer-y="25" data-layout-features="footer"'
        f"{header_attributes}>"
        '<g data-source-ids="p1|n1 p2|n2"><path data-source-ids="p1|n1"/></g></svg>',
        encoding="utf-8",
    )
    invalid = tmp_path / "invalid.svg"
    invalid.write_text("<html/>", encoding="utf-8")
    svg_id, invalid_id = uploads.register_many([svg, invalid])
    app = create_app()
    app.dependency_overrides[get_render_actions] = lambda: RenderActions(
        uploads=uploads
    )
    client = TestClient(app)
    url = "/render/page-navigation"
    ids = [svg_id, "missing", invalid_id]

    assert (
        client.post(url, json={"svg_file_ids": ids}).json()[0]["status"] == "uncached"
    )
    response = client.post(url, json={"svg_file_ids": ids, "build_missing": True})
    assert response.status_code == 200
    ready, missing, invalid_page = response.json()
    assert ready == {
        "svg_file_id": svg_id,
        "status": "ready",
        "source_ids": ["p1|n1", "p2|n2"],
        "playback": {"start": 0, "end": 480, "ppq": 480},
        "layout": {
            "drawing": "0 10 300 400",
            "margin_y": 15,
            "footer_y": 25,
            "features": ["footer"],
            "header_gap": expected_gap,
        },
    }
    assert missing["status"] == "missing"
    assert invalid_page["status"] == "invalid"
    assert client.post(url, json={"svg_file_ids": [svg_id]}).json() == [ready]

    stored = uploads.get_path(svg_id)
    assert stored is not None
    stored.write_text('<svg><path data-source-ids="new-note"/></svg>', encoding="utf-8")
    assert (
        client.post(url, json={"svg_file_ids": [svg_id]}).json()[0]["status"]
        == "uncached"
    )
    fresh = client.post(
        url, json={"svg_file_ids": [svg_id], "build_missing": True}
    ).json()[0]
    assert fresh["source_ids"] == ["new-note"]
    assert fresh["playback"] is None
    assert (
        client.post(url, json={"svg_file_ids": ["../outside.svg"]}).status_code == 422
    )


def test_render_error_uses_structured_api_response() -> None:
    app = create_app()

    @app.get("/_test/render-error")
    def raise_render_error() -> None:
        raise RenderError("渲染器未生成任何简谱 SVG 页面")

    response = TestClient(app).get("/_test/render-error")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "key": "issue.render",
            "params": {},
            "detail": "渲染器未生成任何简谱 SVG 页面",
        },
        "stage": "render",
    }


def test_exec_errors_are_mapped_at_the_api_boundary() -> None:
    client = TestClient(create_app())

    missing_file = client.get("/files/definitely-missing")
    missing_export = client.post(
        "/export/midi",
        json={"musicxml_file_id": "definitely-missing"},
    )
    invalid_render = client.post("/render/batch-a4", json={"pages": []})

    assert missing_file.status_code == 404
    assert missing_file.json() == {
        "error": {"key": "issue.fileId", "params": {"id": "definitely-missing"}},
        "stage": "files",
    }
    assert missing_export.status_code == 404
    assert missing_export.json() == {
        "error": {"key": "issue.fileId", "params": {"id": "definitely-missing"}},
        "stage": "files",
    }
    assert invalid_render.status_code == 400
    assert invalid_render.json() == {
        "error": {
            "key": "issue.validation",
            "params": {},
            "detail": "至少需要一个待渲染页面",
        },
        "stage": "validation",
    }


def test_jianpu_syntax_error_uses_coded_validation_response() -> None:
    response = TestClient(create_app()).post(
        "/export/musicxml-text",
        json={"jianpu_text": "1=C\n4/4\n45 |"},
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "key": "diagnostic.token",
            "params": {"value": "45", "line": 3, "column": 1},
        },
        "stage": "validation",
        "code": "jianpu_syntax",
    }


def test_jianpu_parser_validation_errors_use_the_same_output_block_code() -> None:
    response = TestClient(create_app()).post(
        "/export/musicxml-text",
        json={
            "jianpu_text": "instrument=unknown\n1=C\n4/4\n1 2 3 4 |",
        },
    )

    assert response.status_code == 400
    assert response.json()["code"] == "jianpu_syntax"


def test_batch_jianpu_syntax_error_keeps_the_page_context_for_editor_jump() -> None:
    response = TestClient(create_app()).post(
        "/render/batch-a4",
        json={
            "pages": [
                {"jianpu_text": "1=C\n4/4\n1 2 3 4 |"},
                {"jianpu_text": "// @page 2\n1=C\n4/4\n1 2 3 4 |"},
            ],
        },
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["code"] == "jianpu_syntax"
    assert payload["error"]["params"]["sourcePage"] == 2
    assert (
        payload["error"]["params"]["line"] == payload["error"]["params"]["column"] == 1
    )


def test_batch_render_tolerates_a_measure_syntax_error() -> None:
    response = TestClient(create_app()).post(
        "/render/batch-a4",
        json={
            "pages": [
                {"jianpu_text": "1=C\n4/4\n1 2 3 4 | 5 6 45 | 1 2 3 4 |"},
            ],
        },
    )

    assert response.status_code == 200
    boxes = response.json()["pages"][0]["measure_boxes"]
    assert [box["measure_number"] for box in boxes] == [1, 2, 3]


def test_invalid_time_signature_is_a_coded_validation_error_not_500() -> None:
    response = TestClient(create_app()).post(
        "/export/musicxml-text",
        json={"jianpu_text": "1=C\n4/0\n1 2 3 4 |"},
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["stage"] == "validation"
    assert payload["code"] == "jianpu_syntax"
    assert payload["error"]["key"] == "diagnostic.meter"
    assert payload["error"]["params"]["value"] == "4/0"


def test_multi_part_measure_count_mismatch_uses_a_dedicated_code() -> None:
    jianpu_text = (
        '// @part 1 name="a"\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n'
        '// @part 2 name="b"\n1=C\n4/4\n1 2 3 4 |'
    )
    response = TestClient(create_app()).post(
        "/render/batch-a4",
        json={"pages": [{"jianpu_text": jianpu_text}]},
    )

    assert response.status_code == 400
    payload = response.json()
    assert payload["stage"] == "validation"
    assert payload["code"] == "jianpu_measure_count"
    assert payload["error"]["key"] == "diagnostic.partCounts"
    assert "a=2" in payload["error"]["params"]["counts"]
    assert "b=1" in payload["error"]["params"]["counts"]


def test_jianpu_svg_request_accepts_page_image_for_ocr_overlay() -> None:
    schema = create_app().openapi()["components"]["schemas"]["RenderJianpuSvgRequest"]

    assert "page_image_file_id" in schema["properties"]
    assert "accidental_mode" in schema["properties"]


class SlowRenderActions:
    def render_jianpu_svg(
        self,
        req: RenderJianpuSvgRequest,
    ) -> RenderJianpuSvgResponse:
        time.sleep(0.2)
        return RenderJianpuSvgResponse(svg_file_id=f"rendered-{req.musicxml_file_id}")


def test_render_route_offloads_blocking_render_work() -> None:
    async def scenario() -> tuple[float, bool, str]:
        start = time.perf_counter()
        task = asyncio.create_task(
            render_jianpu_svg(
                RenderJianpuSvgRequest(musicxml_file_id="score"),
                actions=SlowRenderActions(),
            )
        )
        await asyncio.sleep(0.01)
        elapsed = time.perf_counter() - start
        still_running = not task.done()
        result = await task
        return elapsed, still_running, result.svg_file_id

    elapsed, still_running, svg_file_id = asyncio.run(scenario())

    assert elapsed < 0.1
    assert still_running
    assert svg_file_id == "rendered-score"


class SlowExportActions:
    def export_midi(
        self,
        musicxml_file_id: str,
        filename: str | None = None,
    ) -> ExportResponse:
        time.sleep(0.2)
        return ExportResponse(
            file_id=f"exported-{musicxml_file_id}",
            filename=filename or "score.mid",
        )


def test_export_route_offloads_blocking_export_work() -> None:
    async def scenario() -> tuple[float, bool, str]:
        start = time.perf_counter()
        task = asyncio.create_task(export_midi("score", actions=SlowExportActions()))
        await asyncio.sleep(0.01)
        elapsed = time.perf_counter() - start
        still_running = not task.done()
        result = await task
        return elapsed, still_running, result.file_id

    elapsed, still_running, file_id = asyncio.run(scenario())

    assert elapsed < 0.1
    assert still_running
    assert file_id == "exported-score"


class SlowSettingsActions(SettingsActions):
    def clear_cache(self) -> CacheCleanupResponse:
        time.sleep(0.2)
        return CacheCleanupResponse(
            cache_dir="cache",
            before_bytes=1,
            after_bytes=0,
            freed_bytes=1,
            removed_items=1,
            preserved_uploads=0,
        )


def test_cache_size_is_separate_from_settings_and_does_not_load_uploads(
    tmp_path, monkeypatch
):
    from score_trans.services.storage import cache_service

    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "preview.svg").write_bytes(b"<svg/>")
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    service.set("work_dir", str(cache))

    def unexpected_upload_service(*args, **kwargs):
        pytest.fail("Reading cache usage must not initialize the upload index")

    monkeypatch.setattr(cache_service, "UploadService", unexpected_upload_service)
    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)
    for response in (client.get("/settings"), client.put("/settings", json={})):
        assert response.status_code == 200
        assert "cache_size_bytes" not in response.json()
    assert client.get("/settings/cache/size").json() == {"cache_size_bytes": 6}


def test_clear_cache_route_offloads_blocking_file_deletion() -> None:
    async def scenario() -> tuple[float, bool, int]:
        start = time.perf_counter()
        from score_trans.exec.tasks.actions import TaskActions

        tasks = TaskActions()
        start = time.perf_counter()
        task = asyncio.create_task(
            clear_cache(actions=SlowSettingsActions(), tasks=tasks)
        )
        await asyncio.sleep(0.01)
        elapsed = time.perf_counter() - start
        still_running = not task.done()
        result = await task
        return elapsed, still_running, result.removed_items

    elapsed, still_running, removed_items = asyncio.run(scenario())

    assert elapsed < 0.1
    assert still_running
    assert removed_items == 1


def test_missing_task_and_overlay_preserve_http_not_found_details() -> None:
    with TestClient(create_app()) as client:
        for url, detail in (
            ("/tasks/never-submitted", "Task not found"),
            (
                "/history/recognition/never-submitted/overlay/1",
                "Recognition overlay unavailable",
            ),
        ):
            response = client.get(url)
            assert response.status_code == 404
            assert response.json() == {"detail": detail}
