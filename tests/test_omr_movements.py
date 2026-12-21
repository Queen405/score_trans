from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.exec.pipeline.recognition import FullPipelineAction, PipelineRun
from score_trans.models.common.errors import ExternalToolError
from score_trans.models.settings.config import ToolConfig
from score_trans.services.recognize import external_tools
from score_trans.utils.warnings import collect_warnings

from .omr_movements import _attrs, _join, _movement, _note


def test_tracks_follow_names_through_renumbering_and_absence(tmp_path: Path) -> None:
    _movement(tmp_path, 1, {"P1": ("Piano", [_attrs(2, 3) + _note("C", 11, 6)])})
    _movement(
        tmp_path,
        2,
        {
            "P1": ("Solo", [_attrs(1) + _note("E", 12)]),
            "P2": ("Piano", [_attrs(1) + _note("D", 13)]),
        },
    )
    _movement(tmp_path, 3, {"P1": ("Solo", [_attrs(1) + _note("F", 14)])})
    with collect_warnings() as warnings:
        root = _join(tmp_path)
    assert any(w.key == "warning.movementParts" for w in warnings)
    assert len({p.get("id") for p in root.findall("part-list/score-part")}) == 2
    assert len(root.findall("part")) == 2
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    assert {
        s.part_name: [m.events[0].source_ids for m in s.measures] for s in scores
    } == {"Piano": [["s1:i11"], ["s1:i13"], []], "Solo": [[], ["s1:i12"], ["s1:i14"]]}
    assert all([m.duration for m in s.measures] == [3, 4, 4] for s in scores)
    assert not any(len(m.events) != 1 for s in scores for m in s.measures)


def test_skipped_bar_is_padded_in_place_without_changing_divisions(
    tmp_path: Path,
) -> None:
    _movement(
        tmp_path,
        1,
        {
            "P1": ("A", [_attrs(1) + _note("C", 1), _note("D", 2), _note("E", 3)]),
            "P2": ("B", [_attrs(2) + _note("F", 4, 8), _note("G", 5, 8)]),
        },
    )
    path = tmp_path / "scan.mvt1.musicxml"
    tree = ET.parse(path)
    tree.findall("part[@id='P2']/measure")[1].set("number", "3")
    tree.write(path, encoding="utf-8")
    _movement(
        tmp_path,
        2,
        {
            "P1": ("A", [_attrs(1) + _note("C", 6)]),
            "P2": ("B", [_attrs(1) + _note("D", 7)]),
        },
    )
    with collect_warnings() as messages:
        root = _join(tmp_path)
    ms = root.findall("part[@id='P2']/measure")
    assert [m.findtext("note/pitch/step") for m in ms] == ["F", None, "G", "D"]
    assert [w.key for w in messages] == ["warning.movementMeasures"]
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    assert [m.events[0].duration for m in scores[1].measures] == [4, 4, 4, 4]


def test_later_instrument_definitions_and_reordered_references(tmp_path: Path) -> None:
    for i, instruments in enumerate([["Flute"], ["Oboe", "Flute"]], 1):
        _movement(tmp_path, i, {"P1": ("Woodwinds", [_attrs(1) + _note("C", i)])})
        path = tmp_path / f"scan.mvt{i}.musicxml"
        tree = ET.parse(path)
        definition = tree.find("part-list/score-part")
        for j, name in enumerate(instruments, 1):
            element = ET.SubElement(definition, "score-instrument", id=f"P1-I{j}")
            ET.SubElement(element, "instrument-name").text = name
        ET.SubElement(tree.find("part/measure/note"), "instrument", id="P1-I1")
        tree.write(path, encoding="utf-8")
    root = _join(tmp_path)
    names = {
        item.get("id"): item.findtext("instrument-name")
        for item in root.findall(".//score-instrument")
    }
    assert [names[n.get("id")] for n in root.findall(".//note/instrument")] == [
        "Flute",
        "Oboe",
    ]


def test_matching_ids_alone_do_not_replace_an_instrument(tmp_path: Path) -> None:
    _movement(tmp_path, 1, {"P1": ("Flute", [_note("C", 1)])})
    _movement(tmp_path, 2, {"P1": ("Cello", [_note("D", 2)])}, "urn:musicxml")
    root = _join(tmp_path)
    assert [p.findtext("part-name") for p in root.findall("part-list/score-part")] == [
        "Flute",
        "Cello",
    ]
    assert [
        [m.findtext("note/pitch/step") for m in p.findall("measure")]
        for p in root.findall("part")
    ] == [["C", None], [None, "D"]]


def test_pipeline_returns_review_warning_and_keeps_raw_movements(
    tmp_path: Path, monkeypatch
) -> None:
    def export(source, output_dir, config):
        _movement(output_dir, 1, {"P1": ("A", [_attrs(1) + _note("C", 1)])})
        _movement(
            output_dir,
            2,
            {
                "P1": ("A", [_attrs(1) + _note("D", 2)]),
                "P2": ("B", [_attrs(1) + _note("E", 3)]),
            },
        )

    monkeypatch.setattr(external_tools, "_run_audiveris", export)
    source = tmp_path / "scan.png"
    source.write_bytes(b"png")
    output = FullPipelineAction().execute(
        source, tmp_path / "out", run=PipelineRun(ToolConfig(work_dir=tmp_path))
    )
    assert output.pages and any(
        w.key == "warning.movementParts" for w in output.warnings
    )
    assert len(list((tmp_path / "out/omr").glob("*.mvt*"))) == 2
    assert {a.source_id for a in output.text_anchors} >= {"s1:i1", "s1:i2", "s1:i3"}


def test_invalid_xml_is_not_accepted_as_an_empty_instrument(tmp_path: Path) -> None:
    _movement(tmp_path, 1, {"P1": ("Piano", [_note("C", 1)])})
    (tmp_path / "scan.mvt2.musicxml").write_text("<score-partwise>")
    with pytest.raises(ExternalToolError):
        _join(tmp_path)


def test_duplicate_default_names_use_clef_when_omr_restarts_local_ids(
    tmp_path: Path,
) -> None:
    def staff(clef: str, uid: int) -> str:
        return (
            f"<attributes><divisions>1</divisions><clef><sign>{clef}</sign></clef></attributes>"
            + _note("C", uid)
        )

    _movement(
        tmp_path,
        1,
        {"P1": ("Voice", [staff("G", 1)]), "P2": ("Voice", [staff("F", 2)])},
    )
    _movement(tmp_path, 2, {"P1": ("Voice", [staff("F", 3)])})
    merged = _join(tmp_path)
    assert merged.find("part[@id='P1']/measure[@number='2']/note/rest") is not None
    assert (
        merged.find("part[@id='P2']/measure[@number='2']/note").get("id")
        == "st__n-s1-i3"
    )
