"""将记号按乐器筛选并归一到乐谱事件，提供解析、绘制和提示词共用的语义。"""

from __future__ import annotations

from ...models.common.types import InstrumentProfile, normalize_instrument_profile
from ...models.score import Event
from .mark_catalog import PERFORMANCE_MARKS, MarkCategory, PerformanceMark

_BY_ID = {mark.id: mark for mark in PERFORMANCE_MARKS}


_BY_TOKEN = {mark.token: mark for mark in PERFORMANCE_MARKS}


if len(_BY_ID) != len(PERFORMANCE_MARKS):
    raise ValueError("演奏标记规范 ID 必须全局唯一")


if len(_BY_TOKEN) != len(PERFORMANCE_MARKS):
    raise ValueError("演奏标记文本 token 必须全局唯一")


_BY_ALIAS = {
    alias.strip().lower().replace("_", "-").replace(" ", "-"): mark
    for mark in PERFORMANCE_MARKS
    for alias in (
        mark.id,
        *mark.aliases,
        *((mark.custom_musicxml,) if mark.custom_musicxml else ()),
    )
}


def get_performance_mark(mark_id: str) -> PerformanceMark | None:
    return _BY_ID.get(mark_id)


def mark_for_token(token: str) -> PerformanceMark | None:
    return _BY_TOKEN.get(token.strip())


def canonical_mark_id(name: str) -> str | None:
    normalized = name.strip().lower().replace("_", "-").replace(" ", "-")
    mark = _BY_ALIAS.get(normalized)
    return mark.id if mark else None


def mark_token(name: str) -> str | None:
    mark_id = canonical_mark_id(name)
    mark = _BY_ID.get(mark_id or "")
    return mark.token if mark else None


def normalize_event_marks(event: Event) -> None:
    source_groups: tuple[tuple[MarkCategory, list[str]], ...] = (
        (
            "articulation",
            [
                *event.articulations,
                *([event.articulation] if event.articulation else []),
            ],
        ),
        ("ornament", list(event.ornaments)),
        ("technical", list(event.technical)),
    )
    categorized: dict[MarkCategory, list[str]] = {
        "articulation": [],
        "ornament": [],
        "technical": [],
    }
    seen: set[str] = set()
    for source_category, group in source_groups:
        for raw in group:
            mark_id = canonical_mark_id(raw)
            if mark_id is not None:
                if mark_id in seen:
                    continue
                mark = _BY_ID[mark_id]
                if mark.category == "spanner":
                    continue
                categorized[mark.category].append(mark.id)
                seen.add(mark.id)
                continue
            unknown_key = f"{source_category}:{raw}"
            if unknown_key in seen:
                continue
            categorized[source_category].append(raw)
            seen.add(unknown_key)
    event.articulations = categorized["articulation"]
    event.articulation = event.articulations[0] if event.articulations else None
    event.ornaments = categorized["ornament"]
    event.technical = categorized["technical"]


def event_mark_ids(
    articulations: list[str],
    ornaments: list[str],
    technical: list[str],
) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in (*articulations, *ornaments, *technical):
        mark_id = canonical_mark_id(raw)
        if mark_id and mark_id not in seen:
            result.append(mark_id)
            seen.add(mark_id)
    return result


def profile_marks(profile: InstrumentProfile) -> list[PerformanceMark]:
    profile = normalize_instrument_profile(profile)
    marks: list[PerformanceMark] = []
    for mark in PERFORMANCE_MARKS:
        if profile == "general":
            if "general" not in mark.profiles or not mark.recommended_in_general:
                continue
        elif profile not in mark.profiles and "general" not in mark.profiles:
            continue
        marks.append(mark)
    return marks


def instrument_prompt(profile: InstrumentProfile) -> str:
    profile = normalize_instrument_profile(profile)
    if profile == "general":
        return (
            "当前为普通识别模式。不要猜测二胡、阮、古筝等乐器专属技巧，"
            "只输出通用简谱标记。"
        )
    display_name = {
        "erhu": "二胡",
        "ruan": "阮",
        "guzheng": "古筝",
    }[profile]
    rows = [
        f"{mark.syntax or f'^{mark.token}'}={mark.label_for(profile)}"
        for mark in profile_marks(profile)
        if profile in mark.profiles and mark.token
    ]
    extra = "；".join(rows)
    range_rule = (
        "连线滑音写成“3 ^lh 5”，^lh 放在目标音前；整小节颤弓可在小节开头写 (^l)。"
        if profile == "erhu"
        else (
            "滑音写成“3 ^lh 5”，^lh 放在目标音前；"
            "琶音后必须是和弦；"
            "整小节轮指可在小节开头写 (^l)。"
            if profile == "ruan"
            else (
                "有时值滑音写成“3 ^lh 5”或“5 ^lh 3”，^lh 放在目标音前；"
                "双托、双抹和琶音后必须是和弦；"
                "上、下行刮奏只标记音群第一个音；"
                "整小节摇指可在小节开头写 (^l)。"
            )
        )
    )
    return (
        f"当前为{display_name}识别模式。识别图片中的演奏技巧并使用以下语法："
        f"{extra}。{range_rule}只使用目录中列出的技巧，不要输出长颤音波浪线。"
    )
