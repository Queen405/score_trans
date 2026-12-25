"""和弦附加音的值对象、无歧义文本标签与属性序列化。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

_ALTER_MARKS = {2: "##", 1: "#", 0: "", -1: "b", -2: "bb"}
_DEGREE_TOKEN_RE = re.compile(
    r"(?P<kind>add|omit|no)?(?P<alter>##|bb|#|b)?(?P<value>\d+)"
)
_KIND_TEXT_ALIASES = {"sus": "suspended-fourth"}


@dataclass(frozen=True, slots=True)
class ChordDegree:
    value: str
    alter: int = 0
    degree_type: str = "add"


def alter_mark(alter: int) -> str:
    return _ALTER_MARKS.get(alter, "#" * alter if alter > 0 else "b" * -alter)


def degree_tokens(degree: ChordDegree) -> tuple[str, str]:
    value = f"{alter_mark(degree.alter)}{degree.value}"
    if degree.degree_type == "add":
        token = f"add{value}"
        return token, token
    if degree.degree_type == "subtract":
        return f"omit{value}", f"no{value}"
    if degree.degree_type == "alter":
        return value, value
    token = f"{degree.degree_type}{value}"
    return token, token


def degree_suffix(
    degrees: list[ChordDegree], base_text: str = "", base_explicit: bool = False
) -> str:
    visible = []
    for degree in degrees:
        token, alternate = degree_tokens(degree)
        if base_explicit and base_text in {token, alternate}:
            continue
        visible.append((degree, token))
    if not visible:
        return ""
    if len(visible) > 1 or visible[0][0].degree_type == "alter":
        return "(" + ",".join(token for _, token in visible) + ")"
    return visible[0][1]


def degrees_to_json(degrees: list[ChordDegree]) -> str:
    return json.dumps(
        [
            {"value": item.value, "alter": item.alter, "type": item.degree_type}
            for item in degrees
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def degrees_from_json(raw: str) -> list[ChordDegree]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
        return [
            ChordDegree(
                value=str(item["value"]),
                alter=int(item.get("alter", 0)),
                degree_type=str(item.get("type", "add")),
            )
            for item in items
        ]
    except (ValueError, TypeError, KeyError, AttributeError):
        return []


def _degree_from_token(token: str) -> ChordDegree | None:
    match = _DEGREE_TOKEN_RE.fullmatch(token)
    if match is None:
        return None
    symbol = match.group("alter") or ""
    alter = -len(symbol) if symbol.startswith("b") else len(symbol)
    kind = match.group("kind") or "alter"
    if kind == "no":
        kind = "subtract"
    return ChordDegree(match.group("value"), alter, kind)


def _degrees_from_suffix(suffix: str) -> list[ChordDegree] | None:
    if not suffix:
        return []
    parenthesized = suffix.startswith("(") and suffix.endswith(")")
    body = suffix[1:-1] if parenthesized else suffix
    tokens = body.split(",") if parenthesized else [body]
    if not all(tokens):
        return None
    degrees = [_degree_from_token(token) for token in tokens]
    if any(degree is None for degree in degrees):
        return None
    return [degree for degree in degrees if degree is not None]


def parse_chord_suffix(
    suffix: str, reverse_kinds: dict[str, str]
) -> tuple[str, str, bool, list[ChordDegree]]:
    if not suffix:
        return "major", "", False, []
    if suffix in reverse_kinds:
        return reverse_kinds[suffix], suffix, False, []

    aliases = {**reverse_kinds, **_KIND_TEXT_ALIASES}
    for base in sorted((item for item in aliases if item), key=len, reverse=True):
        if not suffix.startswith(base):
            continue
        degrees = _degrees_from_suffix(suffix[len(base) :])
        if degrees is None:
            continue
        explicit = base in _KIND_TEXT_ALIASES
        return aliases[base], base, explicit, degrees

    degrees = _degrees_from_suffix(suffix)
    if degrees:
        return "major", "", False, degrees
    return "other", suffix, True, []
