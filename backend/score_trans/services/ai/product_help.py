"""为工作台助手按问题选取随桌面端发布的操作说明。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

import yaml

from ...models.common.errors import AITranscriptionError

_MAX_TOPICS = 4
_MAX_FOLLOW_UP_TURNS = 4
_FOLLOW_UP = re.compile(
    r"^(?:那|然后|还是|仍然|还要|这个|具体|怎么调|在哪|继续|再说|调高|调低|"
    r"多少合适|调到多少|试了|我试过|我都试|没用|没效果|不管用|能详细|上面说的|"
    r"what about|where|still|then|how much|which one|that didn't work)",
    re.IGNORECASE,
)
_HTTP_STATUS = re.compile(
    r"(?:^|http(?:/\d\.\d)?|status(?:[ _]code)?|状态码|错误码|报错|报|返回|响应|error)"
    r"""[\s:：="'为是]*(4\d{2}|5\d{2})(?!\d|[页行小节])"""
)


@dataclass(frozen=True, slots=True)
class _Topic:
    title: str
    match: tuple[str, ...]
    signals: tuple[str, ...]
    guide: str

    def rank(self, question: str) -> tuple[int, int, int]:
        # 具体的错误特征比日志尾部常见的“导出失败”更有定位价值。
        signals = [key for key in self.signals if key in question]
        terms = [key for key in self.match if key in question]
        return (
            max(map(len, signals), default=0),
            max(map(len, terms), default=0),
            len(terms),
        )


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def _query(text: str) -> str:
    # 只把有请求语境的数字作为状态码，避免把堆栈行号、源页或小节号误判为限流。
    return _HTTP_STATUS.sub(r" http \1", _normalize(text))


def _follow_up_context(current: str, prior_questions: tuple[str, ...]) -> str:
    """从最新问题向前找到本轮追问的起点，不跨越独立话题。"""
    context: list[str] = []
    for previous in prior_questions[:_MAX_FOLLOW_UP_TURNS]:
        if len(current) > 48 or not _FOLLOW_UP.match(current):
            break
        current = _query(previous)
        context.append(current)
    return "\n".join(context)


def _terms(values: list[str]) -> tuple[str, ...]:
    if not isinstance(values, list) or not all(
        isinstance(term, str) and term.strip() for term in values
    ):
        raise ValueError("关键词须为非空字符串列表")
    return tuple(dict.fromkeys(_normalize(term) for term in values))


@cache
def _manual() -> tuple[str, tuple[_Topic, ...]]:
    resource = files("score_trans.config").joinpath("assistant_help.yaml")
    try:
        data = yaml.safe_load(resource.read_text(encoding="utf-8"))
        topics = tuple(
            _Topic(
                title=title,
                match=_terms(item["match"]),
                signals=_terms(item.get("signals", [])),
                guide=item["guide"].strip(),
            )
            for title, item in data["topics"].items()
        )
        return data["overview"].strip(), topics
    except (
        OSError,
        yaml.YAMLError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise AITranscriptionError(
            "无法加载工作台助手使用指南 assistant_help.yaml"
        ) from exc


def product_help(question: str, prior_questions: tuple[str, ...] = ()) -> str:
    """保留功能导航，最多补充四条操作说明。用户文本只参与匹配。"""
    overview, topics = _manual()
    current = _query(question)
    prior = _follow_up_context(current, prior_questions)
    ranked = [(item.rank(current), item.rank(prior), item) for item in topics]
    ranked.sort(key=lambda entry: entry[:2], reverse=True)
    sections = [overview]
    for score, context, topic in ranked[:_MAX_TOPICS]:
        if not any(score) and not any(context):
            break
        sections.append(f"【{topic.title}】\n{topic.guide}")
    return "\n\n".join(sections)
