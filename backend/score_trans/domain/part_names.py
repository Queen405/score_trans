"""按原始 MusicXML 分谱 ID 绑定 OCR 名称，独立于拆谱表和拆声线。"""

from __future__ import annotations

import re
from collections import defaultdict

from ..models.provenance.schemas import SourceTextAttachment, TextPlacementAnchor
from ..models.score import JianpuScore

_PREFIX = "part-name:"
_BLOCK = re.compile(
    r"<\|ref\|>text<\|/ref\|>\s*<\|det\|>\[\[([\d, ]+)\]\]<\|/det\|>([^<]*)"
)


def is_part_name(item: SourceTextAttachment) -> bool:
    return item.role == "instrument" and item.id.startswith(_PREFIX)


def clean_name(text: str) -> str:
    name = " ".join(text.split())
    if not 1 <= len(name) <= 80 or not any(c.isalpha() for c in name):
        return ""
    if not re.fullmatch(r"[\w .,/()（）、，'’♭♯&+\-]+", name) or "//" in name:
        return ""
    return re.sub(r"^([A-G])b(?=\s)", r"\1♭", name)


def _slot(coords: str, count: int) -> int | None:
    values = coords.replace(" ", "").split(",")
    if len(values) != 4 or any(not v or len(v) > 4 for v in values):
        return None
    left, top, right, bottom = map(int, values)
    if not (0 <= left < right <= 1000 and 0 <= top < bottom <= 1000):
        return None
    index = (top + bottom) * count // 2000
    # 拒绝跨格的大框，容许边缘少量越界。
    if top * count < index * 1000 - 200 or bottom * count > index * 1000 + 1500:
        return None
    return index


def name_attachment(pid: str, name: str) -> SourceTextAttachment:
    return SourceTextAttachment(
        id=_PREFIX + pid,
        text=name,
        role="instrument",
        anchor=TextPlacementAnchor(kind="score_start"),
    )


def part_name_attachments(content: str, ids: list[str]) -> list[SourceTextAttachment]:
    if not ids:
        return []
    slots: dict[int, list[str]] = defaultdict(list)
    for coords, text in _BLOCK.findall(content):
        index = _slot(coords, len(ids))
        if index is not None:
            slots[index].append(clean_name(text))
    return [
        name_attachment(ids[index], names[0])
        for index, names in sorted(slots.items())
        if len(names) == 1 and names[0]
    ]


def _placeholder(name: str) -> bool:
    return not name or bool(re.fullmatch(r"(?:voice|part|声部)\s*\d*", name, re.I))


def apply_part_names(
    scores: list[JianpuScore], items: list[SourceTextAttachment]
) -> None:
    names = {
        a.id.removeprefix(_PREFIX): clean_name(a.text) for a in items if is_part_name(a)
    }
    for score in scores:
        name = names.get(score.musicxml_part_id or "")
        if name and _placeholder(score.part_name):
            score.part_name = name
