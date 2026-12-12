"""转写结果按整份文档校验。分谱同时起拍，分页保留各源页的归属。"""

from __future__ import annotations

from ....domain.parse.jianpu_text import parse_jianpu_parts
from ....domain.write.jianpu_text import score_to_jianpu_text, scores_to_jianpu_text
from ....models.common.types import AccidentalMode
from ....models.score import JianpuScore
from ....utils.jianpu_pages import PAGE_MARKER_RE


def _timeline(scores: list[JianpuScore]) -> list[tuple]:
    """按分谱、小节记录事件的起拍与长度，防止规范化把并行谱表串成连续小节。"""
    return [
        (
            score.page_index,
            score.part_name,
            score.part_staff,
            [
                [(event.start, event.duration, event.kind) for event in measure.events]
                for measure in score.measures
            ],
        )
        for score in scores
    ]


def validate_jianpu_text(
    text: str,
    *,
    title: str | None = None,
    normalize: bool = True,
    accidental_mode: AccidentalMode = "auto",
    check_measure_durations: bool = False,
) -> tuple[str, list[str]]:
    try:
        parts = parse_jianpu_parts(text, title=title)
    except ValueError as exc:
        return text, [str(exc)]

    scores = [part.score for part in parts]
    errors: list[str] = []
    if check_measure_durations:
        for part in parts:
            prefix = f"第 {part.part_index + 1} 分谱，" if len(parts) > 1 else ""
            for index, measure in enumerate(part.score.measures, start=1):
                errors.extend(
                    f"{prefix}第 {index} 小节：{error}"
                    for error in measure.validation_errors
                )

    # 单声部的整篇解析会合并各页。保留原文中的页界和跨页记号。
    if not normalize or PAGE_MARKER_RE.search(text):
        return text, errors
    before = _timeline(scores)
    try:
        if len(parts) == 1 and not parts[0].part_name and not parts[0].body_start_utf16:
            rendered = score_to_jianpu_text(scores[0], accidental_mode=accidental_mode)
        else:
            rendered = scores_to_jianpu_text(scores, accidental_mode=accidental_mode)
        if _timeline([p.score for p in parse_jianpu_parts(rendered)]) != before:
            return text, [*errors, "规范化改变了分谱或时值，已保留转写原文"]
    except ValueError as exc:
        return text, [*errors, str(exc)]
    return rendered, errors
