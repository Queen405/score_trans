"""还原 MusicXML 乐器与谱表的从属关系。

简谱编辑时每个谱表占一个分谱。只有从 1 起连续编号、同名且来源一致的相邻谱表
才共用 MusicXML part。第二次读到 staff 1 时另起一件乐器。
"""

from __future__ import annotations

from dataclasses import replace

from ....models.score import JianpuScore, Measure


def group_staves(scores: list[JianpuScore]) -> list[list[JianpuScore]]:
    groups: list[list[JianpuScore]] = []
    for score in scores:
        if groups:
            group = groups[-1]
            first = group[0]
            if (
                first.part_staff == "1"
                and score.part_staff == str(len(group) + 1)
                and score.page_index == first.page_index
                and score.part_name == first.part_name
                and score.musicxml_part_id == first.musicxml_part_id
            ):
                group.append(score)
                continue
        groups.append([score])
    return groups


def _column(measures: tuple[Measure, ...]) -> Measure:
    """同一小节各谱表共用调拍和小节线。声线内的起拍保持相对于小节起点。"""
    first = measures[0]
    for measure in measures[1:]:
        if (measure.target_key, measure.beats_per_measure, measure.beat_type) != (
            first.target_key,
            first.beats_per_measure,
            first.beat_type,
        ):
            raise ValueError(f"大谱表第 {first.source_number} 小节的调号或拍号不一致")
    return replace(
        first,
        events=[
            replace(event, staff=str(i), voice=event.voice or str(i))
            for i, measure in enumerate(measures, 1)
            for event in measure.events
        ],
        text_blocks=[
            replace(block, staff=str(i))
            for i, measure in enumerate(measures, 1)
            for block in measure.text_blocks
        ],
    )


def combine_staves(group: list[JianpuScore]) -> JianpuScore:
    """各谱表合并后统一求 divisions，复用按 staff 和 voice 写入的精确时间轴。"""
    first = group[0]
    if len(group) == 1:
        return first
    if any(len(part.measures) != len(first.measures) for part in group):
        raise ValueError("同一乐器各谱表的小节数必须一致")
    clefs = _staff_clefs(group)
    return replace(
        first,
        part_staff=None,
        clefs_by_staff=clefs,
        measures=[
            _column(measures)
            for measures in zip(*(part.measures for part in group), strict=True)
        ],
        text_blocks=[
            replace(block, staff=str(i))
            for i, score in enumerate(group, 1)
            for block in score.text_blocks
        ],
    )


def _staff_clefs(group: list[JianpuScore]) -> dict[str, tuple[str, int]]:
    clefs = {}
    for i, part in enumerate(group, 1):
        default = ("F", 4) if i == 2 else ("G", 2)
        clefs[str(i)] = (part.clef_sign or default[0], part.clef_line or default[1])
    return clefs
