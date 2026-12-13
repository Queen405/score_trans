from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pytest
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.utils.warnings import collect_warnings

from .omr_movements import _attrs, _join, _movement, _note


def _split_system(path: Path, offset: int = 0) -> None:
    _movement(
        path,
        1,
        {"P1": ("Solo", [_attrs(1) + _note("", 1), _note("", 2), _note("", 3)])},
    )
    dummy = '<note><rest measure="yes"/><duration>8</duration></note>'
    hidden = '<attributes><divisions>2</divisions><staff-details print-object="no"/></attributes>'
    _movement(
        path,
        2,
        {
            "P1": ("Solo", [hidden + dummy, dummy, dummy, _note("E", 4, 8)]),
            "P2": (
                "Piano",
                [
                    _attrs(2) + _note("C", 5, 8),
                    _note("D", 6, 8),
                    _note("E", 7, 8),
                    _note("F", 8, 8),
                ],
            ),
        },
    )

    def stacks(dx: int) -> str:
        return "".join(
            f'<stack left="{a + dx}" right="{a + 100 + dx}"/>' for a in (10, 110, 210)
        )

    with ZipFile(path / "scan.omr", "w") as z:
        z.writestr(
            "sheet#1/sheet#1.xml",
            f"""<sheet><page><system>{stacks(0)}<part id="1"><staff/></part></system></page>
        <page><system indented="true">{stacks(offset)}<part id="2"><staff/></part></system>
        <system><stack left="5" right="310"/><part id="1"><staff/></part><part id="2"><staff/></part></system></page></sheet>""",
        )


@pytest.mark.parametrize("change", ["visible", "fermata", "partial"])
def test_vertical_join_requires_only_hidden_plain_measure_rests(
    tmp_path: Path, change: str
) -> None:
    _split_system(tmp_path)
    path = tmp_path / "scan.mvt2.musicxml"
    tree = ET.parse(path)
    bar = tree.findall("part/measure")[1]
    if change == "visible":
        ET.SubElement(
            ET.SubElement(bar, "attributes"), "staff-details", {"print-object": "yes"}
        )
    elif change == "fermata":
        ET.SubElement(ET.SubElement(bar.find("note"), "notations"), "fermata")
    else:
        bar.find("note/rest").attrib.clear()
    tree.write(path, encoding="utf-8")
    with collect_warnings() as warnings:
        root = _join(tmp_path)
    assert len(root.findall("part[@id='P1']/measure")) == 7
    assert [w.key for w in warnings] == ["warning.movementParts"]
    if change == "fermata":
        assert root.find(".//fermata") is not None


def test_vertical_omr_join_retains_notes_and_divisions(tmp_path: Path) -> None:
    _split_system(tmp_path)
    with collect_warnings() as messages:
        root = _join(tmp_path)
    assert [len(p.findall("measure")) for p in root.findall("part")] == [4, 4]
    assert [w.key for w in messages] == ["warning.movementAligned"]
    assert sorted(n.get("id") for n in root.findall(".//note")) == [
        f"st__n-s1-i{x}" for x in range(1, 9)
    ]
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    assert all(m.events[0].duration == 4 for s in scores for m in s.measures)


def test_no_overlap_guess_on_offset_barlines_or_unreadable_book(tmp_path: Path) -> None:
    _split_system(tmp_path, offset=22)
    for damaged in (False, True):
        if damaged:
            (tmp_path / "scan.omr").write_bytes(b"bad")
        with collect_warnings() as messages:
            root = _join(tmp_path)
        assert [len(p.findall("measure")) for p in root.findall("part")] == [7, 7]
        assert any(w.key == "warning.movementParts" for w in messages)


def test_real_source_rest_is_not_replaced_when_geometry_matches(tmp_path: Path) -> None:
    _split_system(tmp_path)
    lower = tmp_path / "scan.mvt2.musicxml"
    lower.write_text(
        lower.read_text(encoding="utf8").replace(
            "<note>", '<note id="st__n-s1-i9">', 1
        ),
        encoding="utf8",
    )
    root = _join(tmp_path)
    assert len(root.findall("part[@id='P1']/measure")) == 7
    assert root.find(".//note[@id='st__n-s1-i9']") is not None


def test_complementary_staff_rows_rejoin_only_until_a_real_note_is_added(
    tmp_path: Path,
) -> None:
    _split_system(tmp_path)
    visible = '<attributes><staff-details print-object="yes"/></attributes>'
    hidden = '<attributes><staff-details print-object="no"/></attributes>'
    dummy = '<note><rest measure="yes"/><duration>4</duration></note>'
    both = (
        _note("F", 20).replace("</note>", "<staff>1</staff></note>")
        + "<backup><duration>4</duration></backup>"
        + _note("G", 21).replace("</note>", "<staff>2</staff></note>")
    )
    piano = hidden.replace(
        "<staff-details", "<divisions>1</divisions><staves>2</staves><staff-details"
    )
    _movement(
        tmp_path,
        2,
        {
            "P1": (
                "Solo",
                [hidden + dummy, dummy, dummy, visible + _note("E", 4), _note("G", 5)],
            ),
            "P2": (
                "Piano",
                [piano + dummy, dummy, dummy, visible + both, hidden + dummy],
            ),
            "P3": (
                "Voice",
                [
                    visible + _note("C", 6),
                    _note("D", 7),
                    _note("E", 8),
                    hidden + dummy,
                    visible + _note("A", 9),
                ],
            ),
            "P4": (
                "Voice",
                [
                    visible + _note("D", 10),
                    _note("F", 11),
                    _note("G", 12),
                    hidden + dummy,
                    visible + _note("B", 13),
                ],
            ),
        },
    )
    bars = "".join(f'<stack left="{x}" right="{x + 100}"/>' for x in (10, 110, 210))
    with ZipFile(tmp_path / "scan.omr", "w") as z:
        z.writestr(
            "sheet#1/sheet#1.xml",
            f"""<sheet><page><system>{bars}<part id="1"><staff/></part></system></page>
        <page><system indented="true">{bars}<part id="3"><staff/></part><part id="4"><staff/></part></system>
        <system><part id="1"><staff/></part><part id="2"><staff/><staff/></part></system>
        <system><part id="1"><staff/></part><part id="3"><staff id="8"/></part><part id="4"><staff id="9"/></part>
        <part-group symbol="brace" first-staff="8" last-staff="9"/></system></page></sheet>""",
        )
    root = _join(tmp_path)
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    assert [(s.part_name, s.part_staff) for s in scores] == [
        ("Solo", None),
        ("Piano", "1"),
        ("Piano", "2"),
    ]
    for hand, ids in zip(
        scores[1:], [[6, 7, 8, 20, 9], [10, 11, 12, 21, 13]], strict=True
    ):
        assert [m.events[0].source_ids for m in hand.measures] == [
            [f"s1:i{i}"] for i in ids
        ]
    root.find("part[@id='P2']/measure/note").set("id", "st__n-s1-i30")
    assert len(musicxml_to_scores(ET.tostring(root, encoding="unicode"))) == 5
