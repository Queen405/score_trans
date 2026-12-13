from __future__ import annotations

import json
from pathlib import Path

from .omr_movements import _attrs, _join, _movement, _note


def test_restarting_part_and_bar_numbers_relink_marks_and_candidate_glyphs(
    tmp_path: Path,
) -> None:
    _movement(tmp_path, 1, {"P1": ("A", [_attrs(1) + _note("C", 1)])})
    _movement(tmp_path, 2, {"P1": ("B", [_attrs(1) + _note("D", 2)])})
    shape = {"bounds": dict(x=1, y=2, width=3, height=4), "hit_path": "M1 2"}
    sidecar = tmp_path / "score-link-map.json"
    sheet = dict(
        sheet_index=1,
        width=10,
        height=10,
        overlay_file="overlay.png",
        elements=[
            dict(
                **shape,
                source_id="s1:i2",
                inter_id=2,
                shape="NOTEHEAD_BLACK",
                grade=1,
                musicxml_locator={"contains": "n-s1-i2"},
            )
        ],
        glyphs=[
            dict(
                **shape,
                glyph_id=f"g{i}",
                measure={"segment": i, "ordinal": 1, "part_id": "P1", "number": "1"},
            )
            for i in (1, 2)
        ],
    )
    sidecar.write_text(json.dumps({"version": 3, "sheets": [sheet]}), encoding="utf8")
    merged = _join(tmp_path)
    sheet = json.loads(sidecar.read_text(encoding="utf8"))["sheets"][0]
    assert sheet["elements"][0]["measure"] == {"part_id": "P2", "number": "2"}
    assert [g["measure"] for g in sheet["glyphs"]] == [
        {"part_id": "P1", "number": "1"},
        {"part_id": "P2", "number": "2"},
    ]
    assert merged.findtext("part[@id='P2']/measure[@number='2']/note/pitch/step") == "D"


def test_export_order_distinguishes_two_measures_with_same_printed_number(
    tmp_path: Path,
) -> None:
    _movement(tmp_path, 1, {"P1": ("A", [_attrs(1) + _note("", 1), _note("C", 2)])})
    xml = tmp_path / "scan.mvt1.musicxml"
    xml.write_text(
        xml.read_text(encoding="utf8").replace('number="2"', 'number="1"'),
        encoding="utf8",
    )
    _movement(tmp_path, 2, {"P1": ("A", [_attrs(1) + _note("D", 3)])})
    sidecar = tmp_path / "score-link-map.json"
    glyphs = [
        dict(
            glyph_id=str(order),
            bounds=dict(x=1, y=1, width=2, height=2),
            hit_path="M1 1",
            measure=dict(segment=1, ordinal=order, part_id="P1", number="1"),
        )
        for order in (1, 2)
    ]
    sheet = dict(
        sheet_index=1,
        height=100,
        width=100,
        overlay_file="o.png",
        elements=[],
        glyphs=glyphs,
    )
    sidecar.write_text(json.dumps({"version": 3, "sheets": [sheet]}), encoding="utf8")
    root = _join(tmp_path)
    assert [m.get("number") for m in root.findall("part/measure")] == ["1", "2", "3"]
    mapped = json.loads(sidecar.read_text(encoding="utf8"))["sheets"][0]["glyphs"]
    assert [g["measure"]["number"] for g in mapped] == ["1", "2"]
