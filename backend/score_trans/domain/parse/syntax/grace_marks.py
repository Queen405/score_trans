"""解析倚音并保留每个小音符在原文中的独立位置。"""

from __future__ import annotations

import re

from ....models.common.messages import msg
from ....models.score import GracePosition, JianpuPitch
from ...notation.jianpu_tokens import grace_pitch_spans
from ..notation_types import _syntax_error, _Token
from .parse_events import _parse_pitch


def _parse_grace_mark(
    raw: str, token: _Token, offset: int = 0
) -> tuple[GracePosition, list[JianpuPitch]] | None:
    match = re.fullmatch(r"\^(?P<position>q|h)\{(?P<body>[^{}]*)\}", raw)
    if match is None:
        return None
    body = match.group("body")
    pitches = []
    for start, end in grace_pitch_spans(body):
        part = body[start:end].strip()
        if not part.strip(","):
            raise _syntax_error(token, msg("diagnostic.graceEmpty"))
        pitch = _parse_pitch(part, token)
        if token.start_utf16 is not None:
            # Grace pitch syntax contains only single UTF-16 code units.
            base = token.start_utf16 + offset + match.start("body")
            pitch.grace_span_utf16 = (base + start, base + end)
        pitches.append(pitch)
    position: GracePosition = "before" if match.group("position") == "q" else "after"
    return position, pitches
