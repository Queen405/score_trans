"""识别已经按 voice 展开的分谱行，避免重复展开。"""

from __future__ import annotations

from ...models.score import JianpuScore


def _has_single_voice(score: JianpuScore) -> bool:
    voices = {
        (event.voice or "1").strip() or "1"
        for measure in score.measures
        for event in measure.events
        if not event.generated
    }
    return len(voices) <= 1


def expanded_voice_rows(
    rows_by_staff: dict[tuple[object, ...], list[JianpuScore]],
    planned_counts: dict[tuple[object, ...], int],
) -> bool:
    if all(len(rows) == 1 for rows in rows_by_staff.values()):
        return False
    for staff, rows in rows_by_staff.items():
        if len(rows) != planned_counts.get(staff):
            return False
        if any(not _has_single_voice(score) for score in rows):
            return False
    return True
