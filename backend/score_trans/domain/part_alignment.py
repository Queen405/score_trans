"""跨页和跨乐章共用的分谱对应关系。同名乐器的左右手各自占据一个位置。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace

from ..models.score import Event, JianpuScore, Measure


@dataclass(frozen=True, slots=True)
class PartIdentity:
    name: str
    staff: str = ""
    xml_id: str = ""
    clef: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return " ".join(self.name.casefold().split()), self.staff


def _known_slots(
    rows: list[PartIdentity], indices: list[int], known: list[PartIdentity]
) -> dict[int, int]:
    """识别引擎常把多个乐器都命名为 Voice。唯一的谱号对优先于局部编号。"""

    def unique_clefs(items: dict[int, PartIdentity]) -> dict[str, int]:
        grouped: dict[str, list[int]] = defaultdict(list)
        for i, part in items.items():
            if part.clef:
                grouped[part.clef].append(i)
        return {k: v[0] for k, v in grouped.items() if len(v) == 1}

    previous = unique_clefs(dict(enumerate(known)))
    current = unique_clefs({i: rows[i] for i in indices})
    return {i: previous[clef] for clef, i in current.items() if clef in previous}


def _match_group(
    rows: list[PartIdentity], indices: list[int], known: list[PartIdentity]
) -> dict[int, int]:
    """分谱 ID 只在同名同谱表内消歧。不同文件都可能从 P1 开始编号。"""
    matched = _known_slots(rows, indices, known)
    available = set(range(len(known))).difference(matched.values())
    by_id = {p.xml_id: i for i, p in enumerate(known) if p.xml_id}
    for index in indices:
        slot = by_id.get(rows[index].xml_id)
        if index not in matched and slot in available:
            matched[index] = slot
            available.remove(slot)
    free_slots = iter(sorted(available))
    for index in indices:
        if index in matched:
            continue
        slot = next(free_slots, None)
        if slot is None:
            slot = len(known)
            known.append(rows[index])
        matched[index] = slot
    return matched


TrackKey = tuple[tuple[str, str], int]


def track_keys(pages: list[list[PartIdentity]]) -> list[list[TrackKey]]:
    """先用分谱最完整的一页确定同名乐器的相对顺序，再映射只出现部分乐器的页。"""
    known: dict[tuple[str, str], list[PartIdentity]] = defaultdict(list)
    result: list[list[TrackKey]] = [[] for _ in pages]
    for number in sorted(range(len(pages)), key=lambda i: -len(pages[i])):
        rows = pages[number]
        groups: dict[tuple[str, str], list[int]] = defaultdict(list)
        for index, row in enumerate(rows):
            groups[row.key].append(index)
        slots = {}
        for key, indices in groups.items():
            slots.update(_match_group(rows, indices, known[key]))
        result[number] = [(row.key, slots[i]) for i, row in enumerate(rows)]
    return result


def _score_identities(
    page: list[JianpuScore], numbered: set[str]
) -> list[PartIdentity]:
    # 同一件钢琴可能在某页被识别成两个同名分谱。缺少 staff 标签时按该乐器
    # 在本页内出现的次序对齐，不能沿用整页的行号。
    counts: dict[str, int] = defaultdict(int)
    identities = []
    for score in page:
        name = " ".join(score.part_name.casefold().split())
        counts[name] += 1
        staff = score.part_staff or (str(counts[name]) if name in numbered else "")
        identities.append(
            PartIdentity(
                name, staff, score.musicxml_part_id or "", score.clef_sign or ""
            )
        )
    return identities


def score_page_keys(pages: list[list[JianpuScore]]) -> list[list[TrackKey]]:
    numbered = {
        " ".join(s.part_name.casefold().split())
        for page in pages
        for s in page
        if s.part_staff
    }
    return track_keys([_score_identities(page, numbered) for page in pages])


def _silent_measure(source: Measure) -> Measure:
    # 休止沿用本列的实际时值、拍号、反复与房子，不能借用其他乐器的歌词或源码。
    rest = Event(
        kind="rest", duration=source.duration, generated=True, measure_rest=True
    )
    return replace(
        source,
        events=[rest],
        beats=[],
        text_blocks=[],
        validation_errors=[],
        source_start_utf16=None,
        source_end_utf16=None,
        source_page_index=source.source_page_index,
        syntax_error=None,
        absent_part=True,
    )


def _silent_page(identity: JianpuScore, reference: JianpuScore) -> JianpuScore:
    return replace(
        identity,
        page_index=reference.page_index,
        page_input_file_name=reference.page_input_file_name,
        title=reference.title,
        tempo=reference.tempo,
        beats=reference.beats,
        beat_type=reference.beat_type,
        source_key=reference.source_key,
        target_key=reference.target_key,
        text_blocks=[],
        validation_errors=[],
        measures=[_silent_measure(m) for m in reference.measures],
    )


def aligned_parts(scores: list[JianpuScore]) -> list[list[JianpuScore]]:
    """每条轨道逐页占位，避免缺席整页的声部提前进入。保留原分谱与原文的对应关系。"""
    grouped: dict[int, list[JianpuScore]] = defaultdict(list)
    for score in scores:
        grouped[score.page_index].append(score)
    pages = [sorted(grouped[i], key=lambda s: s.part_index) for i in sorted(grouped)]
    keys = score_page_keys(pages)
    sources = [
        dict(zip(row, page, strict=True)) for row, page in zip(keys, pages, strict=True)
    ]
    tracks = {}
    for page in sorted(sources, key=len, reverse=True):
        for key, score in page.items():
            tracks.setdefault(key, score)
    references = [max(page, key=lambda s: len(s.measures)) for page in pages]
    return [
        [
            page[key] if key in page else _silent_page(identity, reference)
            for page, reference in zip(sources, references, strict=True)
        ]
        for key, identity in tracks.items()
    ]
