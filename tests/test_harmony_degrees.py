"""MusicXML 和弦 kind 与 degree 的标准结构往返回归。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml, musicxml_to_jianpu
from score_trans.domain.notation.harmony import KIND_SUFFIX


def _xml(kind: str, degrees: str = "") -> str:
    return f"""<score-partwise version="4.0"><part-list>
    <score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>4</divisions>
    <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <harmony><root><root-step>C</root-step></root><kind>{kind}</kind>{degrees}</harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>16</duration>
    <type>whole</type></note></measure></part></score-partwise>"""


def _degree(value: int, kind: str = "add", alter: int | None = None) -> str:
    alter_xml = f"<degree-alter>{alter}</degree-alter>" if alter is not None else ""
    return (
        f"<degree><degree-value>{value}</degree-value>{alter_xml}"
        f"<degree-type>{kind}</degree-type></degree>"
    )


def _roundtrip(source: str) -> tuple[str, ET.Element]:
    text = musicxml_to_jianpu(source)
    root = ET.fromstring(jianpu_to_musicxml(text))
    return text, root


@pytest.mark.parametrize("kind", sorted(KIND_SUFFIX))
def test_standard_kind_survives_text_and_musicxml_roundtrip(kind: str) -> None:
    text, root = _roundtrip(_xml(kind))
    assert root.findtext(".//harmony/kind") == kind
    assert root.find(".//harmony/kind").get("text") is None
    restored = musicxml_to_jianpu(ET.tostring(root, encoding="unicode"))
    assert restored.splitlines()[-1] == text.splitlines()[-1]


def test_legacy_minor_major_seventh_writes_standard_major_minor() -> None:
    text, root = _roundtrip(_xml("minor-major-seventh"))
    assert "{CmMaj7}" in text
    assert root.findtext(".//harmony/kind") == "major-minor"


def test_degree_preserves_base_kind_and_structure() -> None:
    text, root = _roundtrip(_xml("major-seventh", _degree(9)))
    assert "{Cmaj7add9}" in text
    harmony = root.find(".//harmony")
    assert harmony.findtext("kind") == "major-seventh"
    assert harmony.findtext("degree/degree-value") == "9"
    assert harmony.findtext("degree/degree-type") == "add"
    assert harmony.find("degree/degree-alter") is None


@pytest.mark.parametrize("degrees", [(11, 1), (1, 11), (12, 2), (2, 12)])
def test_degree_dedup_uses_exact_tokens(degrees: tuple[int, int]) -> None:
    source = _xml("major", "".join(_degree(value) for value in degrees))
    text, root = _roundtrip(source)
    expected = ",".join(f"add{value}" for value in degrees)
    assert f"{{C({expected})}}" in text
    assert [item.findtext("degree-value") for item in root.findall(".//degree")] == [
        str(value) for value in degrees
    ]


@pytest.mark.parametrize(("alter", "label"), [(-1, "C(b5)"), (1, "C(#5)")])
def test_alter_degree_does_not_change_chord_root(alter: int, label: str) -> None:
    text, root = _roundtrip(_xml("major", _degree(5, "alter", alter)))
    assert f"{{{label}}}" in text
    harmony = root.find(".//harmony")
    assert harmony.findtext("root/root-step") == "C"
    assert harmony.find("root/root-alter") is None
    assert harmony.findtext("kind") == "major"
    assert harmony.findtext("degree/degree-value") == "5"
    assert harmony.findtext("degree/degree-alter") == str(alter)
    assert harmony.findtext("degree/degree-type") == "alter"
