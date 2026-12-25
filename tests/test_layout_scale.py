"""整体缩放、旧配置读取与保存后重开的版式标识。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from score_trans.dao.history.codecs import (
    dump_render_layout_override,
    load_render_layout_override,
)
from score_trans.dao.layout_scale import restored_layout_key
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.models.render.layout import A4LayoutRequest, A4_UNITS_PER_MM
from score_trans.services.render.options import A4LayoutOptions, RenderOptions
from score_trans.services.render.publication_style import _a4_renderer
from score_trans.services.settings.defaults import settings_defaults


@pytest.mark.parametrize("old,new", [(65, 74), (84, 95), (88, 100), (100, 114)])
def test_old_settings_rebase_once_and_keep_paper_margins(
    tmp_path: Path, old: int, new: int
) -> None:
    path = tmp_path / "settings.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executemany(
            "INSERT INTO settings VALUES (?, ?)",
            [
                ("jianpu_content_scale_percent", str(old)),
                ("jianpu_part_gap_px", "12"),
                ("jianpu_voice_gap_px", "0"),
                ("jianpu_margin_right_mm", "17"),
                ("jianpu_header_gap_mm", "5"),
            ],
        )
    for _ in range(2):
        dao = SettingsDao(path, defaults=settings_defaults())
        assert int(dao.get("jianpu_content_scale_percent")) == new
        assert float(dao.get("jianpu_part_gap_px")) * new / 100 == pytest.approx(
            12, abs=0.01
        )
        assert float(dao.get("jianpu_header_gap_mm")) * new / 100 == pytest.approx(
            5, abs=0.01
        )
        assert float(dao.get("jianpu_voice_gap_px")) == 0
        assert dao.get("jianpu_margin_right_mm") == "17"
    dao.set("jianpu_content_scale_percent", "88")
    assert (
        SettingsDao(path, defaults=settings_defaults()).get(
            "jianpu_content_scale_percent"
        )
        == "88"
    )


def test_saved_override_and_its_cache_key_are_rebased_together() -> None:
    raw = '{"jianpu_content_scale_percent":84,"jianpu_system_gap_px":2.7,"jianpu_lyric_line_gap_px":10}'
    key = '["84:px270:20:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:px1000~90:90","auto","auto","all",1]'
    result = load_render_layout_override(raw)
    assert result and result.jianpu_content_scale_percent == 95
    normalized = restored_layout_key(key)
    assert json.loads(normalized)[0] == A4LayoutOptions.from_request(result).key
    assert restored_layout_key(normalized) == normalized
    assert load_render_layout_override(dump_render_layout_override(result)) == result
    assert restored_layout_key("layout-custom") == "layout-custom"


def test_fresh_install_lyric_pixel_defaults_match_publication_style() -> None:
    defaults = settings_defaults()
    assert defaults["jianpu_lyric_line_gap_px"] == "6.59"
    assert defaults["jianpu_lyric_note_gap_px"] == "11.15"

    renderer = _a4_renderer(
        RenderOptions(),
        A4LayoutOptions(
            lyric_line_gap_px=float(defaults["jianpu_lyric_line_gap_px"]),
            lyric_note_gap_px=float(defaults["jianpu_lyric_note_gap_px"]),
        ),
    )
    assert renderer.style.lyric_clearance == pytest.approx(22.0 * 0.9, abs=0.01)
    assert renderer.style.lyric_verse_clearance == pytest.approx(13.0 * 0.9, abs=0.01)


@pytest.mark.parametrize("scale", [25, 50, 63, 88, 100, 150])
@pytest.mark.parametrize("columns", [0, 4])
def test_overall_scale_keeps_base_dimensions_and_paper(
    scale: int, columns: int
) -> None:
    request = A4LayoutRequest(
        jianpu_content_scale_percent=scale, jianpu_measures_per_system=columns
    )
    assert load_render_layout_override(dump_render_layout_override(request)) == request
    defaults = _a4_renderer(
        RenderOptions(), A4LayoutOptions(measures_per_system=columns)
    )
    renderer = _a4_renderer(RenderOptions(), A4LayoutOptions.from_request(request))
    assert renderer.coordinate_scale == pytest.approx(0.88 * scale / 100)
    style = renderer.style
    assert style.page_width * renderer.coordinate_scale == pytest.approx(1240)
    assert style.page_height * renderer.coordinate_scale == pytest.approx(1754)
    assert style.margin_left * renderer.coordinate_scale == pytest.approx(
        10 * A4_UNITS_PER_MM
    )
    assert style.footer_clearance * renderer.coordinate_scale == pytest.approx(
        2 * A4_UNITS_PER_MM
    )
    for name in (
        "note_size",
        "lyric_size",
        "annotation_size",
        "title_size",
        "stroke_width",
        "octave_dot_radius",
        "rhythm_line_gap",
        "system_gap",
        "part_gap",
        "voice_row_gap",
        "lyric_clearance",
        "header_system_gap",
    ):
        assert getattr(style, name) == getattr(defaults.style, name)
