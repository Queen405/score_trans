"""供乐章合并和原谱定位测试构造最小分谱。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from score_trans.services.recognize.movements import _select_musicxml_output


def _note(step: str, uid: int, length: int = 4) -> str:
    content = (
        f"<pitch><step>{step}</step><octave>4</octave></pitch>"
        if step
        else '<rest measure="yes"/>'
    )
    return f'<note id="st__n-s1-i{uid}">{content}<duration>{length}</duration></note>'


def _movement(
    folder: Path, number: int, parts: dict[str, tuple[str, list[str]]], ns: str = ""
) -> None:
    names = "".join(
        f'<score-part id="{pid}"><part-name>{name}</part-name></score-part>'
        for pid, (name, _) in parts.items()
    )
    lines = []
    for pid, (_, bars) in parts.items():
        measures = "".join(
            f'<measure number="{i}">{bar}</measure>' for i, bar in enumerate(bars, 1)
        )
        lines.append(f'<part id="{pid}">{measures}</part>')
    xml = f'<score-partwise xmlns="{ns}"><part-list>{names}</part-list>{"".join(lines)}</score-partwise>'
    (folder / f"scan.mvt{number}.musicxml").write_text(xml, encoding="utf8")


def _attrs(divisions: int, beats: int = 4) -> str:
    return f"<attributes><divisions>{divisions}</divisions><time><beats>{beats}</beats><beat-type>4</beat-type></time></attributes>"


def _join(folder: Path) -> ET.Element:
    return ET.parse(_select_musicxml_output(folder, folder / "scan.png")).getroot()
