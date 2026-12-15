from pathlib import Path

from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.api.dependencies import (
    get_settings_actions,
)
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.settings.actions import SettingsActions
from score_trans.services.settings.settings_service import SettingsService


def test_settings_persists_a4_layout_percentages(tmp_path: Path) -> None:
    app = create_app()
    dao = SettingsDao(tmp_path / "settings.db")
    service = SettingsService(dao)
    service.set("work_dir", str(tmp_path / "work"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)

    initial = client.get("/settings")
    assert initial.status_code == 200
    assert initial.json()["jianpu_content_scale_percent"] == 100
    assert initial.json()["jianpu_system_gap_percent"] == 40
    assert initial.json()["jianpu_short_note_gap_percent"] == 20
    assert initial.json()["jianpu_beat_gap_percent"] == 100
    assert initial.json()["jianpu_break_beams_at_beat"] is True
    assert initial.json()["jianpu_measures_per_system"] == 0
    assert initial.json()["jianpu_balance_systems"] is True
    assert initial.json()["jianpu_margin_top_mm"] == 8
    assert initial.json()["jianpu_margin_bottom_mm"] == 5
    assert initial.json()["jianpu_margin_left_mm"] == 10
    assert initial.json()["jianpu_margin_right_mm"] == 10
    assert initial.json()["jianpu_header_gap_mm"] == 3
    assert initial.json()["jianpu_footer_protection_mm"] == 2
    assert initial.json()["jianpu_note_size_percent"] == 100
    assert initial.json()["jianpu_lyric_size_percent"] == 100
    assert initial.json()["jianpu_title_size_percent"] == 100
    assert initial.json()["jianpu_annotation_size_percent"] == 100
    assert initial.json()["jianpu_part_gap_percent"] == 75
    assert initial.json()["jianpu_voice_gap_percent"] == 80
    assert initial.json()["jianpu_lyric_line_gap_percent"] == 90
    assert initial.json()["jianpu_lyric_note_gap_percent"] == 90

    updated = client.put(
        "/settings",
        json={
            "jianpu_content_scale_percent": 75,
            "jianpu_system_gap_percent": 88,
            "jianpu_short_note_gap_percent": 85,
            "jianpu_beat_gap_percent": 140,
            "jianpu_break_beams_at_beat": True,
            "jianpu_measures_per_system": 8,
            "jianpu_balance_systems": False,
            "jianpu_margin_top_mm": 15.5,
            "jianpu_margin_bottom_mm": 9,
            "jianpu_margin_left_mm": 16,
            "jianpu_margin_right_mm": 17,
            "jianpu_header_gap_mm": 7.5,
            "jianpu_footer_protection_mm": 4,
            "jianpu_note_size_percent": 120,
            "jianpu_lyric_size_percent": 85,
            "jianpu_title_size_percent": 130,
            "jianpu_annotation_size_percent": 95,
            "jianpu_part_gap_percent": 120,
            "jianpu_voice_gap_percent": 130,
            "jianpu_lyric_line_gap_percent": 140,
            "jianpu_lyric_note_gap_percent": 150,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["jianpu_content_scale_percent"] == 75
    assert updated.json()["jianpu_system_gap_percent"] == 88
    assert updated.json()["jianpu_short_note_gap_percent"] == 85
    assert updated.json()["jianpu_beat_gap_percent"] == 140
    assert updated.json()["jianpu_break_beams_at_beat"] is True
    assert updated.json()["jianpu_measures_per_system"] == 8
    assert updated.json()["jianpu_balance_systems"] is False
    assert updated.json()["jianpu_margin_top_mm"] == 15.5
    assert updated.json()["jianpu_margin_bottom_mm"] == 9
    assert updated.json()["jianpu_margin_left_mm"] == 16
    assert updated.json()["jianpu_margin_right_mm"] == 17
    assert updated.json()["jianpu_header_gap_mm"] == 7.5
    assert updated.json()["jianpu_footer_protection_mm"] == 4
    assert updated.json()["jianpu_note_size_percent"] == 120
    assert updated.json()["jianpu_lyric_size_percent"] == 85
    assert updated.json()["jianpu_title_size_percent"] == 130
    assert updated.json()["jianpu_annotation_size_percent"] == 95
    assert updated.json()["jianpu_part_gap_percent"] == 120
    assert updated.json()["jianpu_voice_gap_percent"] == 130
    assert updated.json()["jianpu_lyric_line_gap_percent"] == 140
    assert updated.json()["jianpu_lyric_note_gap_percent"] == 150

    boundaries = client.put(
        "/settings",
        json={
            "jianpu_system_gap_percent": 20,
            "jianpu_short_note_gap_percent": 180,
            "jianpu_beat_gap_percent": 0,
            "jianpu_part_gap_percent": 0,
        },
    )
    assert boundaries.status_code == 200
    assert boundaries.json()["jianpu_system_gap_percent"] == 20
    assert boundaries.json()["jianpu_short_note_gap_percent"] == 180
    assert boundaries.json()["jianpu_beat_gap_percent"] == 0
    assert boundaries.json()["jianpu_part_gap_percent"] == 0

    for invalid in (1, 2, 9, "4", True):
        assert (
            client.put(
                "/settings", json={"jianpu_measures_per_system": invalid}
            ).status_code
            == 422
        )

    for scale in (25, 100, 150):
        assert (
            client.put(
                "/settings", json={"jianpu_content_scale_percent": scale}
            ).json()["jianpu_content_scale_percent"]
            == scale
        )
    for invalid_scale in (24, 151, 99.5):
        assert (
            client.put(
                "/settings", json={"jianpu_content_scale_percent": invalid_scale}
            ).status_code
            == 422
        )
    assert (
        client.put("/settings", json={"jianpu_system_gap_percent": 19}).status_code
        == 422
    )
    assert (
        client.put("/settings", json={"jianpu_short_note_gap_percent": 181}).status_code
        == 422
    )
    assert (
        client.put("/settings", json={"jianpu_beat_gap_percent": 201}).status_code
        == 422
    )


def test_all_a4_request_contracts_expose_layout_controls() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    request_names = (
        "RenderJianpuSvgRequest",
        "RenderJianpuTextSvgRequest",
        "FinalRenderRequest",
        "BatchRenderRequest",
        "PipelineByFileIdRequest",
        "ConversionOptionsDTO",
    )
    for request_name in request_names:
        properties = schemas[request_name]["properties"]
        assert properties["jianpu_content_scale_percent"]["default"] == 100
        assert properties["jianpu_system_gap_percent"]["default"] == 40
        assert properties["jianpu_short_note_gap_percent"]["default"] == 20
        assert properties["jianpu_beat_gap_percent"]["default"] == 100
        assert properties["jianpu_break_beams_at_beat"]["default"] is True
        assert properties["jianpu_measures_per_system"]["default"] == 0
        assert properties["jianpu_measures_per_system"]["enum"] == [0, 3, 4, 5, 6, 7, 8]
        assert properties["jianpu_margin_top_mm"]["default"] == 8
        assert properties["jianpu_margin_bottom_mm"]["default"] == 5
        assert properties["jianpu_margin_left_mm"]["default"] == 10
        assert properties["jianpu_margin_right_mm"]["default"] == 10
        assert properties["jianpu_header_gap_mm"]["default"] == 3
        assert properties["jianpu_footer_protection_mm"]["default"] == 2
        assert properties["jianpu_note_size_percent"]["default"] == 100
        assert properties["jianpu_lyric_size_percent"]["default"] == 100
        assert properties["jianpu_title_size_percent"]["default"] == 100
        assert properties["jianpu_annotation_size_percent"]["default"] == 100
        assert properties["jianpu_part_gap_percent"]["default"] == 75
        assert properties["jianpu_part_gap_percent"]["minimum"] == 0
        assert properties["jianpu_voice_gap_percent"]["default"] == 80
        assert properties["jianpu_lyric_line_gap_percent"]["default"] == 90
        assert properties["jianpu_lyric_note_gap_percent"]["default"] == 90
        for gap in ("system", "part", "voice", "lyric_line", "lyric_note"):
            pixels = properties[f"jianpu_{gap}_gap_px"]["anyOf"][0]
            assert pixels["minimum"] == 0
            assert pixels["maximum"] == 50
        assert properties["jianpu_system_gap_percent"]["minimum"] == 20
        assert properties["jianpu_system_gap_percent"]["maximum"] == 180
        assert properties["jianpu_short_note_gap_percent"]["minimum"] == 20
        assert properties["jianpu_short_note_gap_percent"]["maximum"] == 180
        assert properties["jianpu_beat_gap_percent"]["minimum"] == 0
        assert properties["jianpu_beat_gap_percent"]["maximum"] == 200

    settings_properties = schemas["SettingsUpdateRequest"]["properties"]
    settings_system_gap = settings_properties["jianpu_system_gap_percent"]["anyOf"][0]
    settings_short_note_gap = settings_properties["jianpu_short_note_gap_percent"][
        "anyOf"
    ][0]
    settings_beat_gap = settings_properties["jianpu_beat_gap_percent"]["anyOf"][0]
    assert settings_system_gap["minimum"] == 20
    assert settings_system_gap["maximum"] == 180
    assert settings_short_note_gap["minimum"] == 20
    assert settings_short_note_gap["maximum"] == 180
    assert settings_beat_gap["minimum"] == 0
    assert settings_beat_gap["maximum"] == 200

    live_properties = schemas["LiveJianpuSvgRequest"]["properties"]
    assert live_properties["jianpu_break_beams_at_beat"]["default"] is True

    multipart_properties = schemas["Body_run_pipeline_pipeline_post"]["properties"]
    assert multipart_properties["jianpu_system_gap_percent"]["minimum"] == 20
    assert multipart_properties["jianpu_system_gap_percent"]["maximum"] == 180
    assert multipart_properties["jianpu_short_note_gap_percent"]["minimum"] == 20
    assert multipart_properties["jianpu_short_note_gap_percent"]["maximum"] == 180
    assert multipart_properties["jianpu_beat_gap_percent"]["minimum"] == 0
    assert multipart_properties["jianpu_beat_gap_percent"]["maximum"] == 200
    for gap in ("system", "part", "voice", "lyric_line", "lyric_note"):
        pixels = multipart_properties[f"jianpu_{gap}_gap_px"]["anyOf"][0]
        assert pixels["minimum"] == 0
        assert pixels["maximum"] == 50

    preserving = schemas["PreservingLayoutRequest"]["properties"]
    assert "jianpu_content_scale_percent" not in preserving


def test_settings_selects_and_persists_jianpu_note_font(tmp_path: Path) -> None:
    from score_trans.services.settings.defaults import settings_defaults

    settings = SettingsService(
        SettingsDao(tmp_path / "settings.db", defaults=settings_defaults())
    )
    app = create_app()
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(settings)
    client = TestClient(app)
    settings_json = client.get("/settings").json()
    assert settings_json["jianpu_note_font"] == "arial"
    assert settings_json["jianpu_note_weight"] == 700
    assert (
        client.put(
            "/settings",
            json={"jianpu_note_font": "noto-serif", "jianpu_note_weight": 400},
        ).status_code
        == 200
    )
    saved = client.get("/settings").json()
    assert saved["jianpu_note_font"] == "noto-serif"
    assert saved["jianpu_note_weight"] == 400
    weighted = client.put("/settings", json={"jianpu_note_weight": 520})
    assert weighted.status_code == 200
    assert client.get("/settings").json()["jianpu_note_weight"] == 520
    assert client.put("/settings", json={"jianpu_note_weight": 701}).status_code == 422
    assert (
        client.put("/settings", json={"jianpu_note_font": "unknown"}).status_code == 422
    )


def test_settings_pixel_defaults_and_explicit_override(tmp_path: Path) -> None:
    from score_trans.services.settings.defaults import settings_defaults

    fresh = SettingsActions(
        SettingsService(
            SettingsDao(tmp_path / "fresh.db", defaults=settings_defaults())
        )
    )
    assert fresh.get_settings().jianpu_system_gap_px == 2.70

    app = create_app()
    app.dependency_overrides[get_settings_actions] = lambda: fresh
    client = TestClient(app)
    assert (
        client.put("/settings", json={"jianpu_voice_gap_px": 50.01}).status_code == 422
    )
    assert (
        client.put(
            "/settings",
            json={"jianpu_voice_gap_px": 0, "jianpu_balance_systems": False},
        ).status_code
        == 200
    )
    persisted = client.get("/settings").json()
    assert persisted["jianpu_balance_systems"] is False
    assert persisted["jianpu_voice_gap_px"] == 0
    assert persisted["jianpu_system_gap_px"] == 2.70


def test_settings_rejects_unsupported_target_key(tmp_path: Path) -> None:
    app = create_app()
    dao = SettingsDao(tmp_path / "settings.db")
    service = SettingsService(dao)
    service.set("work_dir", str(tmp_path / "work"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)

    response = TestClient(app).put("/settings", json={"target_key": "D#"})

    assert response.status_code == 422


def test_settings_persist_audiveris_binarization_threshold(tmp_path: Path) -> None:
    app = create_app()
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)

    assert client.get("/settings").json()["audiveris_binarization_threshold"] == 0
    updated = client.put("/settings", json={"audiveris_binarization_threshold": 210})
    assert updated.status_code == 200
    assert updated.json()["audiveris_binarization_threshold"] == 210
    assert service.load().audiveris_binarization_threshold == 210
    assert (
        client.put(
            "/settings", json={"audiveris_binarization_threshold": 255}
        ).status_code
        == 422
    )


def test_settings_persist_pdf_upload_dpi(tmp_path: Path) -> None:
    app = create_app()
    service = SettingsService(SettingsDao(tmp_path / "settings.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)

    assert client.get("/settings").json()["pdf_upload_dpi"] == 0
    updated = client.put("/settings", json={"pdf_upload_dpi": 400})
    assert updated.status_code == 200
    assert updated.json()["pdf_upload_dpi"] == 400
    assert service.load().pdf_upload_dpi == 400
    assert (
        client.put("/settings", json={"pdf_upload_dpi": 0}).json()["pdf_upload_dpi"]
        == 0
    )
    assert client.put("/settings", json={"pdf_upload_dpi": 71}).status_code == 422
    assert client.put("/settings", json={"pdf_upload_dpi": 601}).status_code == 422


def test_jianpu_text_svg_request_accepts_page_image_for_ocr_overlay() -> None:
    schema = create_app().openapi()["components"]["schemas"][
        "RenderJianpuTextSvgRequest"
    ]

    assert "page_image_file_id" in schema["properties"]
    assert "ocr_text" in schema["properties"]
    assert "include_ocr_text" in schema["properties"]


def test_copista_recognition_settings(tmp_path: Path) -> None:
    from score_trans.services.settings.settings_service import tool_config

    app = create_app()
    service = SettingsService(SettingsDao(tmp_path / "copista.db"))
    app.dependency_overrides[get_settings_actions] = lambda: SettingsActions(service)
    client = TestClient(app)
    initial = client.get("/settings").json()
    assert initial["copista_confidence"] == 5
    assert initial["copista_candidate_floor"] == 1
    assert not initial["copista_candidates"] and not initial["copista_attention"]
    changes = {
        "copista_confidence": 12,
        "copista_candidate_floor": 2.5,
        "copista_candidates": True,
        "copista_attention": True,
    }
    assert client.put("/settings", json=changes).is_success
    for invalid in [0, 51, 2.5, True]:
        assert (
            client.put("/settings", json={"copista_confidence": invalid}).status_code
            == 422
        )
    saved = client.get("/settings").json()
    config = tool_config(service.get_all())
    for key, value in changes.items():
        assert saved[key] == getattr(config, key) == value
    for invalid in [0, 0.01, 50, True]:
        assert (
            client.put(
                "/settings", json={"copista_candidate_floor": invalid}
            ).status_code
            == 422
        )
    assert client.put("/settings", json={"copista_confidence": 1}).is_success
    assert client.get("/settings").json()["copista_candidate_floor"] == 0.9
    assert client.put("/settings", json={"copista_confidence": 5}).is_success
    assert client.get("/settings").json()["copista_candidate_floor"] == 0.9
