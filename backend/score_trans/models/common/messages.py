"""Language-neutral messages shared by progress, diagnostics and failures."""

from __future__ import annotations

import re
from typing import TypeAlias

from pydantic import BaseModel, Field, field_validator

Param: TypeAlias = str | int | float

# Only technical details pass through this filter. Score text, names and
# filenames are data, not templates or credentials.
_HEADER = re.compile(
    r"(?im)^([ \t]*(?:set-cookie|cookie|(?:proxy-)?authorization)[ \t]*:[ \t]*(?:(?:bearer|basic)[ \t]+)?)[^\r\n]+"
)
_SECRET = re.compile(
    r"""(?ix)
    (\b(?:authorization|proxy-authorization|(?:[a-z0-9_]+_)?api[-_]?key|access[-_]?token|
    refresh[-_]?token|token|password|secret|cookie)\b["']?\s*[:=]\s*
    (?:bearer\s+|basic\s+)?|\bbearer\s+)
    (?:"(?:\\.|[^"\\\r\n])*(?:"|$)|'(?:\\.|[^'\\\r\n])*(?:'|$)|\[redacted\]|[^\s,"'&;\]}]+)""",
    re.MULTILINE,
)


def redact_detail(value: str) -> str:
    text = _HEADER.sub(r"\1[redacted]", value)
    text = _SECRET.sub(r"\1[redacted]", text)
    return re.sub(r"\b(?:sk|sk-proj)-[\w-]{8,}", "[redacted]", text)


class LocalizedMessage(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    params: dict[str, Param] = Field(default_factory=dict)
    detail: str | None = None

    @field_validator("detail")
    @classmethod
    def sanitize(cls, value: str | None) -> str | None:
        return redact_detail(value)[:4096] if value else None


def msg(key: str, **params: Param) -> LocalizedMessage:
    return LocalizedMessage(key=key, params=params)


def technical(key: str, detail: str) -> LocalizedMessage:
    return LocalizedMessage(key=key, detail=detail)


def original(text: str) -> LocalizedMessage:
    """Only for pre-localization SQLite rows, without guessing their language."""
    return msg("issue.original", text=redact_detail(text))
