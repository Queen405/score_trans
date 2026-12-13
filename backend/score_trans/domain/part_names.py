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


# 仅比较用，保留原谱写法和演奏员编号，禁止根据缩写猜调或移调。
_ALIASES = {
    "fl": "flute",
    "picc": "piccolo",
    "ob": "oboe",
    "bsn": "bassoon",
    "cl": "clarinet",
    "bs": "bass",
    "sx": "sax",
    "a": "alto",
    "t": "tenor",
    "b": "bari",
    "tpt": "trumpet",
    "tbn": "trombone",
    "bar": "baritone",
    "perc": "percussion",
    "mllt": "mallet",
    "timp": "timpani",
    "vln": "violin",
    "vc": "cello",
    "vla": "viola",
    "hn": "horn",
    "pno": "piano",
}


def _identity(name: str) -> str:
    body = re.sub(r"^[A-G][♭♯]?\s+", "", name).casefold()
    body = re.sub(r" \([^()0-9]+\)$", "", body)
    tokens = re.findall(r"[^\W\d_]+|\d+", body)
    return " ".join(_ALIASES.get(t, t) for t in tokens)


def _best_name(names: set[str]) -> str | None:
    if not names or len({_identity(n) for n in names}) != 1:
        return None
    keys = {m[0] for n in names if (m := re.match(r"^[A-G][♭♯]?\s+", n))}
    qualifiers = {n.split(" (", 1)[1] for n in names if " (" in n}
    if len(keys) > 1 or len(qualifiers) > 1:
        return None
    return max(names, key=lambda n: (len(n), n))


def _eligible_parts(
    scores: list[JianpuScore], items: list[SourceTextAttachment]
) -> dict[str, list[JianpuScore]]:
    observed = {a.id: a.text for a in items if is_part_name(a)}
    parts: dict[str, list[JianpuScore]] = defaultdict(list)
    for score in scores:
        pid = score.musicxml_part_id
        if pid and (
            _placeholder(score.part_name)
            or observed.get(_PREFIX + pid) == score.part_name
        ):
            parts[pid].append(score)
    return parts


def unify_part_names(
    pages: list[tuple[list[JianpuScore], list[SourceTextAttachment]]],
) -> None:
    """只在谱表结构相同、名称不冲突的页面间补全，保留已有 MusicXML 名称。"""
    if len(pages) < 2:
        return
    groups: dict[tuple, list[JianpuScore]] = defaultdict(list)
    for scores, items in pages:
        layout = tuple((s.musicxml_part_id, s.part_staff) for s in scores)
        for pid, parts in _eligible_parts(scores, items).items():
            groups[layout, pid].extend(parts)
    for group in groups.values():
        _unify_group(group)


def _unify_group(group: list[JianpuScore]) -> None:
    names = {
        s.part_name
        for s in group
        if not _placeholder(s.part_name)
    }
    name = _best_name(names)
    if not name:
        return
    for score in group:
        if score.part_name in names or _placeholder(score.part_name):
            score.part_name = name
