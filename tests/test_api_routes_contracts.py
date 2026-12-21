from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import (
    get_settings_actions,
    get_syntax_actions,
)
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.settings.actions import SettingsActions
from score_trans.exec.syntax.actions import (
    MAX_DIAGNOSTICS,
    TRUNCATED_MARKER_ID,
    SyntaxActions,
)
from score_trans.models.common.messages import msg
from score_trans.models.syntax.schemas import LyricLineSummary, SyntaxDiagnostic
from score_trans.services.settings.settings_service import SettingsService
from score_trans.services.syntax.validator import SyntaxValidator


def test_musicxml_to_jianpu_request_accepts_page_image_for_ocr_text() -> None:
    schema = create_app().openapi()["components"]["schemas"]["MusicXmlToJianpuRequest"]

    assert "page_image_file_id" in schema["properties"]
    assert "accidental_mode" in schema["properties"]


def test_generation_requests_accept_accidental_mode() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "accidental_mode" in schemas["SettingsResponse"]["properties"]
    assert "accidental_mode" in schemas["SettingsUpdateRequest"]["properties"]
    assert "accidental_mode" in schemas["PipelineByFileIdRequest"]["properties"]
    assert "accidental_mode" in schemas["FinalRenderRequest"]["properties"]
    assert "accidental_mode" in schemas["PreservingLayoutRequest"]["properties"]


def test_generation_requests_accept_measure_number_mode() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "show_measure_numbers" not in schemas["SettingsResponse"]["properties"]
    assert "measure_number_mode" in schemas["SettingsResponse"]["properties"]
    assert "jianpu_syntax_highlight" in schemas["SettingsResponse"]["properties"]
    assert "jianpu_measure_duration_check" in schemas["SettingsResponse"]["properties"]
    assert "jianpu_auto_transpose" in schemas["SettingsResponse"]["properties"]
    assert "show_measure_numbers" not in schemas["SettingsUpdateRequest"]["properties"]
    assert "measure_number_mode" in schemas["SettingsUpdateRequest"]["properties"]
    assert "jianpu_syntax_highlight" in schemas["SettingsUpdateRequest"]["properties"]
    assert (
        "jianpu_measure_duration_check"
        in schemas["SettingsUpdateRequest"]["properties"]
    )
    assert "jianpu_auto_transpose" in schemas["SettingsUpdateRequest"]["properties"]
    assert (
        "show_measure_numbers" not in schemas["PipelineByFileIdRequest"]["properties"]
    )
    assert "measure_number_mode" in schemas["PipelineByFileIdRequest"]["properties"]
    assert "show_measure_numbers" not in schemas["RenderJianpuSvgRequest"]["properties"]
    assert "measure_number_mode" in schemas["RenderJianpuSvgRequest"]["properties"]
    assert (
        "show_measure_numbers"
        not in schemas["RenderJianpuTextSvgRequest"]["properties"]
    )
    assert "measure_number_mode" in schemas["RenderJianpuTextSvgRequest"]["properties"]
    assert "show_measure_numbers" not in schemas["FinalRenderRequest"]["properties"]
    assert "measure_number_mode" in schemas["FinalRenderRequest"]["properties"]
    assert (
        "show_measure_numbers" not in schemas["PreservingLayoutRequest"]["properties"]
    )
    assert "measure_number_mode" in schemas["PreservingLayoutRequest"]["properties"]


def test_settings_response_schema_exposes_api_keys() -> None:
    properties = create_app().openapi()["components"]["schemas"]["SettingsResponse"][
        "properties"
    ]

    assert "ocr_api_key" in properties
    assert "ai_api_key" in properties
    assert "assistant_api_key" in properties
    assert "ocr_api_key_set" in properties
    assert "ai_api_key_set" in properties
    assert "assistant_api_key_set" in properties


def test_settings_schema_exposes_omr_ocr_toggle() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    assert "enable_omr_ocr" in schemas["SettingsResponse"]["properties"]
    assert "enable_omr_ocr" in schemas["SettingsUpdateRequest"]["properties"]


def test_jianpu_rekey_route_declares_its_request_and_response_schema() -> None:
    # The models used to be defined inside the route body, so they never reached
    # the OpenAPI document and the generated frontend types could not drift-check.
    document = create_app().openapi()
    schemas = document["components"]["schemas"]

    assert "/jianpu/rekey" in document["paths"]
    assert "text" in schemas["JianpuRekeyRequest"]["properties"]
    assert "previous_text" in schemas["JianpuRekeyRequest"]["properties"]
    assert "transposed_text" in schemas["JianpuRekeyResponse"]["properties"]
    # The editor needs the skip reason to tell "nothing to do" apart from a
    # silent failure, so it has to reach the generated frontend types.
    assert "skip_reason" in schemas["JianpuRekeyResponse"]["properties"]
    assert "skip_detail" in schemas["JianpuRekeyResponse"]["properties"]
    assert "anchor_mapping" in schemas["JianpuRekeyResponse"]["properties"]
    assert "诊断" in schemas["RekeyAnchorMapping"]["description"]
    body = document["paths"]["/jianpu/rekey"]["post"]["requestBody"]
    assert body["content"]["application/json"]["schema"]["$ref"].endswith(
        "JianpuRekeyRequest"
    )


def test_jianpu_rekey_transposes_the_segment_after_the_changed_key() -> None:
    client = TestClient(create_app(auth_disabled=True))

    response = client.post(
        "/jianpu/rekey",
        json={"text": "1=G\n4/4\n4 5 6", "previous_text": "1=C\n4/4\n4 5 6"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["transposed_text"] == "1=G\n4/4\nb7, 1 2"
    assert payload["skip_reason"] is None
    assert payload["anchor_mapping"]


def test_jianpu_rekey_reports_a_parse_error_instead_of_failing_silently() -> None:
    # The parser requires a key to open a measure; "1=E" on a line whose previous
    # line has no closing barline is rejected. The route still answers 200 with
    # the input text, but names the reason so the editor can surface it.
    client = TestClient(create_app(auth_disabled=True))
    text = "1=C\n4/4\n1 2 3 4\n1=E 5 6 7 1"

    response = client.post(
        "/jianpu/rekey",
        json={"text": text, "previous_text": "1=C\n4/4\n1 2 3 4\n5 6 7 1"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["transposed_text"] == text
    assert payload["skip_reason"] == "parse_error"
    assert payload["skip_detail"]


def test_jianpu_rekey_rejects_a_missing_field_with_a_validation_error() -> None:
    client = TestClient(create_app(auth_disabled=True))

    response = client.post("/jianpu/rekey", json={"text": "1=G\n1 2 3"})

    assert response.status_code == 422


def test_jianpu_rekey_maps_an_unsupported_key_to_a_validation_error() -> None:
    # 1=D# parses but has no scale table entry; the global ValueError handler
    # turns the domain error into the shared 400 validation envelope.
    client = TestClient(create_app(auth_disabled=True))

    response = client.post(
        "/jianpu/rekey",
        json={"text": "1=D#\n4/4\n1 2 3", "previous_text": "1=C\n4/4\n1 2 3"},
    )

    assert response.status_code == 400
    assert response.json()["stage"] == "validation"


def test_target_key_schema_exposes_supported_keys() -> None:
    property_schema = create_app().openapi()["components"]["schemas"][
        "SettingsResponse"
    ]["properties"]["target_key"]

    enum_values: list[str] = []
    for sub_schema in property_schema.get("anyOf", []):
        enum_values.extend(sub_schema.get("enum", []))
        if "const" in sub_schema:
            enum_values.append(sub_schema["const"])
    if "enum" in property_schema:
        enum_values = property_schema["enum"]

    expected_keys = [
        "Cb",
        "Gb",
        "Db",
        "Ab",
        "Eb",
        "Bb",
        "F",
        "C",
        "G",
        "D",
        "A",
        "E",
        "B",
        "F#",
        "C#",
    ]
    for key in expected_keys:
        assert key in enum_values, f"missing key {key}"
    assert "auto" in enum_values
    assert property_schema["default"] == "auto"


def test_settings_persists_measure_number_mode(tmp_path: Path) -> None:
    app = create_app()
    dao = SettingsDao(tmp_path / "settings.db")
    service = SettingsService(dao)
    service.set("work_dir", str(tmp_path / "work"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)

    response = client.get("/settings")
    assert response.status_code == 200
    assert response.json()["measure_number_mode"] == "row_start"

    response = client.put(
        "/settings", json={"measure_number_mode": "row_start", "target_key": "F#"}
    )
    assert response.status_code == 200
    assert response.json()["measure_number_mode"] == "row_start"
    assert response.json()["target_key"] == "F#"

    response = client.get("/settings")
    assert response.json()["measure_number_mode"] == "row_start"

    response = client.put("/settings", json={"measure_number_mode": "none"})
    assert response.status_code == 200
    assert response.json()["measure_number_mode"] == "none"


def test_measure_review_preferences(tmp_path: Path) -> None:
    app = create_app()
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)
    initial = client.get("/settings").json()
    assert initial["ai_review_enabled"] is True
    assert initial["ai_review_concurrency"] == 1
    assert initial["ai_review_thinking"] is True
    assert initial["ai_review_effort"] == "high"
    assert (
        client.put("/settings", json={"ai_review_effort": "medium"}).status_code == 422
    )
    values = {
        "ai_review_thinking": False,
        "ai_review_effort": "max",
        "ai_review_enabled": False,
        "ai_review_concurrency": 3,
    }
    assert client.put("/settings", json=values).is_success
    for invalid in (0, 5, 9, 1.5, True):
        assert not client.put(
            "/settings", json={"ai_review_concurrency": invalid}
        ).is_success
    saved = client.get("/settings").json()
    assert all(saved[key] == value for key, value in values.items())


def test_settings_persists_jianpu_syntax_highlight(tmp_path: Path) -> None:
    app = create_app()
    dao = SettingsDao(tmp_path / "settings.db")
    service = SettingsService(dao)
    service.set("work_dir", str(tmp_path / "work"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)

    response = client.get("/settings")
    assert response.status_code == 200
    assert response.json()["jianpu_syntax_highlight"] is True
    assert response.json()["jianpu_measure_duration_check"] is True

    response = client.put("/settings", json={"jianpu_syntax_highlight": False})
    assert response.status_code == 200
    assert response.json()["jianpu_syntax_highlight"] is False

    response = client.get("/settings")
    assert response.json()["jianpu_syntax_highlight"] is False

    response = client.put("/settings", json={"jianpu_measure_duration_check": False})
    assert response.status_code == 200
    assert response.json()["jianpu_measure_duration_check"] is False

    response = client.get("/settings")
    assert response.json()["jianpu_measure_duration_check"] is False

    assert response.json()["jianpu_auto_transpose"] is True

    response = client.put("/settings", json={"jianpu_auto_transpose": False})
    assert response.status_code == 200
    assert response.json()["jianpu_auto_transpose"] is False

    response = client.get("/settings")
    assert response.json()["jianpu_auto_transpose"] is False


def test_syntax_measure_duration_warnings_follow_saved_setting(tmp_path: Path) -> None:
    app = create_app(auth_disabled=True)
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    app.dependency_overrides[get_syntax_actions] = lambda: SyntaxActions(
        settings=service
    )
    client = TestClient(app)
    text = "1=C\n4/4\n1 2 3 |"

    diagnostics = client.post("/syntax/validate", json={"jianpu_text": text}).json()[
        "diagnostics"
    ]
    assert len(diagnostics) == 1
    assert diagnostics[0]["severity"] == "warning"
    assert diagnostics[0]["message"]["key"] == "diagnostic.underfull"

    response = client.put(
        "/settings",
        json={"jianpu_measure_duration_check": False},
    )

    assert response.status_code == 200
    assert response.json()["jianpu_measure_duration_check"] is False
    assert client.post("/syntax/validate", json={"jianpu_text": text}).json() == {
        "diagnostics": [],
        "lyrics": [],
    }

    publication_text = "1=C\n4/4\n1 2 3 4 5 & 1 2 3 4 |\n1 2 3 |"
    publication = client.post(
        "/syntax/validate",
        json={"jianpu_text": publication_text, "purpose": "publication"},
    )
    assert publication.status_code == 200
    publication_diagnostics = publication.json()["diagnostics"]
    assert [item["severity"] for item in publication_diagnostics] == [
        "error",
        "warning",
    ]
    assert publication_diagnostics[0]["message"]["key"] == "diagnostic.laneOverflow"
    assert publication_diagnostics[1]["message"]["key"] == "diagnostic.underfull"

    diagnostics = client.post(
        "/syntax/validate",
        json={"jianpu_text": "1=C\n4/4\n45 1 2 | 1 2 3 4 5 |"},
    ).json()["diagnostics"]
    assert [item["severity"] for item in diagnostics] == ["error"]
    assert diagnostics[0]["message"]["key"] == "diagnostic.token"


def test_syntax_validate_truncates_diagnostics_above_limit(tmp_path: Path) -> None:
    app = create_app(auth_disabled=True)
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    app.dependency_overrides[get_syntax_actions] = lambda: SyntaxActions(
        settings=service
    )
    client = TestClient(app)
    text = "1=C\n4/4\n" + "1 | " * 1100

    diagnostics = client.post("/syntax/validate", json={"jianpu_text": text}).json()[
        "diagnostics"
    ]

    assert len(diagnostics) == MAX_DIAGNOSTICS
    assert all(item["severity"] == "warning" for item in diagnostics)
    assert all(item["id"] != TRUNCATED_MARKER_ID for item in diagnostics[:-1])
    marker = diagnostics[-1]
    assert marker["id"] == TRUNCATED_MARKER_ID
    assert marker["message"]["params"]["count"] == MAX_DIAGNOSTICS - 1


def test_publication_diagnostic_limit_keeps_blocking_errors() -> None:
    class FixtureValidator(SyntaxValidator):
        def validate_document(
            self,
            text: str,
            *,
            check_measure_durations: bool = False,
            checkpoint: Callable[[], None] | None = None,
        ) -> tuple[
            list[SyntaxDiagnostic], list[LyricLineSummary], list[SyntaxDiagnostic]
        ]:
            warning = SyntaxDiagnostic(
                id="warning",
                message=msg("warning.other"),
                line=1,
                column=1,
                start=0,
                end=1,
                severity="warning",
            )
            return (
                [warning] * MAX_DIAGNOSTICS
                + [warning.model_copy(update={"id": "blocking", "severity": "error"})],
                [],
                [],
            )

    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_syntax_actions] = lambda: SyntaxActions(
        validator=FixtureValidator()
    )
    response = TestClient(app).post(
        "/syntax/validate", json={"jianpu_text": "1 |", "purpose": "publication"}
    )
    assert response.status_code == 200
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == MAX_DIAGNOSTICS
    assert diagnostics[0]["id"] == "blocking"


def test_upload_pipeline_uses_flat_form_and_the_same_layout_as_registered_files() -> (
    None
):
    from score_trans.api.dependencies import get_pipeline_actions
    from score_trans.models.pipeline.schemas import (
        PipelineByFileIdRequest,
        PipelineOptions,
    )
    from score_trans.models.tasks.schemas import TaskSubmitResponse

    received = []

    class Collector:
        async def submit_pipeline_task(self, file, req, *, tasks):
            received.append((file.filename, await file.read(), req))
            return TaskSubmitResponse(task_id="submitted")

    app = create_app(auth_disabled=True)
    app.dependency_overrides[get_pipeline_actions] = Collector
    fields = {
        "target_key": "G",
        "title": "谱例",
        "jianpu_system_gap_px": "17.126",
        "jianpu_note_weight": "600",
        "jianpu_balance_systems": "false",
    }
    with TestClient(app) as client:
        upload = {"file": ("example.png", b"music")}
        response = client.post("/pipeline", files=upload, data=fields)
        assert response.status_code == 200, response.text
        assert response.json()["task_id"] == "submitted"
        assert (
            client.post(
                "/pipeline", files=upload, data={"jianpu_note_weight": "900"}
            ).status_code
            == 422
        )
    ((name, content, options),) = received
    expected = PipelineByFileIdRequest(file_id="registered", **fields)
    assert name == "example.png" and content == b"music"
    assert options.model_dump() == expected.model_dump(
        exclude={"file_id", "history_page_id"}
    )
    assert options.jianpu_system_gap_px == 17.13
    schema = app.openapi()["components"]["schemas"]["Body_run_pipeline_pipeline_post"]
    assert set(schema["properties"]) == {"file", *PipelineOptions.model_fields}
