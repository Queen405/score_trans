"""把整页 OCR 乐器标签映射到原谱分谱。坐标统一以千分之一页为单位。"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from ...models.score import TextBlock
from .part_names import clean_name
from .voices import is_grand_staff_name


@dataclass(frozen=True, slots=True)
class PartPosition:
    pid: str
    left: float
    center: float
    staves: int


def _targets(system: list[PartPosition], name: str) -> list[tuple[PartPosition, ...]]:
    targets = [(p,) for p in system]
    if is_grand_staff_name(name):
        for a, b in zip(system, system[1:]):
            if a.staves == b.staves == 1 and 0 < b.center - a.center <= 100:
                targets.append((a, b))
    return targets


def _nearest(
    systems: list[list[PartPosition]], name: str, x: float, y: float
) -> tuple[float, tuple[PartPosition, ...]]:
    options = []
    for system in systems:
        for target in _targets(system, name):
            if not 0 <= target[0].left - x <= 160:
                continue
            center = (target[0].center + target[-1].center) / 2
            options.append((abs(center - y), target))
    options.sort(key=lambda pair: pair[0])
    if not options or options[0][0] > 18:
        return 0, ()
    if len(options) > 1 and options[1][0] - options[0][0] < 4:
        return 0, ()
    return 20 - options[0][0], options[0][1]


def _matches(
    systems: list[list[PartPosition]], blocks: list[TextBlock], size: tuple[int, int]
) -> tuple[float, dict[str, list[str]]]:
    votes: dict[str, list[str]] = defaultdict(list)
    quality = 0.0
    for block in blocks:
        name = clean_name(block.text)
        if not name or not block.bbox:
            continue
        x, y, u, v = block.bbox
        if not (0 <= x < u <= size[0] and 0 <= y < v <= size[1]):
            continue
        weight, target = _nearest(
            systems, name, (x + u) * 500 / size[0], (y + v) * 500 / size[1]
        )
        quality += weight
        for hand, p in enumerate(target, 1):
            votes[p.pid].append(name if len(target) == 1 else f"{name} (staff {hand})")
    return quality, votes


def _majority(names: list[str]) -> str | None:
    name, count = Counter(names).most_common(1)[0]
    return name if count * 2 > len(names) else None


def located_names(
    systems: list[list[PartPosition]], blocks: list[TextBlock], size: tuple[int, int]
) -> dict[str, str]:
    labels = [b for b in blocks if b.role == "instrument" and b.bbox]
    if not labels:
        return {}
    # 不同 OCR 响应可能返回原图像素、上传图像素或归一化坐标。整页只能选一个尺度。
    scales = [(1000, 1000), size]
    if max(size) > 2000:
        scales.append(
            (int(size[0] * 2000 / max(size)), int(size[1] * 2000 / max(size)))
        )
    _, votes = max(
        (_matches(systems, labels, s) for s in scales), key=lambda result: result[0]
    )
    names = {pid: name for pid, values in votes.items() if (name := _majority(values))}
    _restore_combined_name(systems, names)
    return names


def _restore_combined_name(
    systems: list[list[PartPosition]], names: dict[str, str]
) -> None:
    # 同一件乐器可能在相邻谱系交替导出为双谱表和两个独立分谱。
    grand = {p.pid for row in systems for p in row if p.staves == 2}
    split = {pid: n.split(" (staff ")[0] for pid, n in names.items() if " (staff " in n}
    if len(grand) != 1 or len(set(split.values())) != 1:
        return
    combined = next(iter(grand))
    for row in systems:
        ids = {p.pid for p in row}
        if combined in ids and ids.intersection(split):
            return
    names.setdefault(combined, next(iter(split.values())))
