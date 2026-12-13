"""Range boundaries use sounding pitches internally and written pitches on paper."""

from __future__ import annotations

import re
from dataclasses import replace
from fractions import Fraction

from ..models.provenance.schemas import TextAnchor
from ..models.score import Event, Measure, TextBlock
from .jianpu_tokens import RANGE_TOKEN

WEDGES = {"<": "crescendo", ">": "diminuendo", "!": "stop"}
OCTAVES = {"8+": 1, "8-": -1, "15+": 2, "15-": -2, "8!": 0}


def boundary(sign: str, start: Fraction, side: str, lane: int) -> TextBlock:
    if sign in WEDGES:
        kind = "wedge"
        attrs = {"type": WEDGES[sign]}
    else:
        kind = "octave-shift"
        shift = OCTAVES[sign]
        attrs = {
            "type": "stop" if not shift else ("down" if shift > 0 else "up"),
            "size": "15" if abs(shift) == 2 else "8",
        }
    return TextBlock(
        sign,
        role="expression",
        start=start,
        placement={"^": "above", "_": "below"}.get(side),
        direction_kind=kind,
        direction_attributes=attrs,
        direction_lane=lane,
        direction_voice=str(lane),
    )


def sign_for(block: TextBlock) -> str:
    attrs = block.direction_attributes
    kind = attrs.get("type")
    if block.direction_kind == "wedge":
        return next((s for s, t in WEDGES.items() if t == kind), "")
    if block.direction_kind == "octave-shift":
        if kind == "stop":
            return "8!"
        if kind in ("up", "down"):
            return ("15" if attrs.get("size") == "15" else "8") + (
                "+" if kind == "down" else "-"
            )
    return ""


def commands_at(
    measure: Measure, lane: int, slots: dict[Fraction, int]
) -> dict[int, list[str]]:
    """Snap MusicXML offsets to writable boundaries without splitting tuplets."""
    commands: dict[int, list[str]] = {}
    openings: dict[str, Fraction] = {}
    points = sorted(slots)
    for block in sorted(measure.text_blocks, key=lambda b: b.start or 0):
        sign = sign_for(block)
        if not sign or block.direction_lane != lane:
            continue
        kind = block.direction_kind or ""
        # 超拍原谱的渐强、渐弱端点仍须落在拍号允许的可写边界内。
        legal = (
            [
                p
                for p in points
                if p <= Fraction(4 * measure.beats_per_measure, measure.beat_type)
            ]
            if kind == "wedge"
            else points
        )
        point = _command_point(block, sign, legal, openings)
        side = {"above": "^", "below": "_"}.get(block.placement or "", "")
        commands.setdefault(slots[point], []).append(f"{chr(92)}{sign}{side}")
    return commands


def _command_point(
    block: TextBlock, sign: str, points: list[Fraction], openings: dict[str, Fraction]
) -> Fraction:
    time = block.start or Fraction()
    kind = block.direction_kind or ""
    if sign.endswith("!"):
        lower = openings.pop(kind, None)
        choices = [t for t in points if lower is None or t > lower]
    else:
        choices = points if time == points[-1] else points[:-1]
    if not choices:
        choices = points
    point = _nearest_boundary(choices, time, kind)
    if not sign.endswith("!"):
        openings[kind] = point
    return point


def _nearest_boundary(choices: list[Fraction], time: Fraction, kind: str) -> Fraction:
    if kind == "octave-shift":
        return next((t for t in choices if t >= time), choices[-1])
    return min(choices, key=lambda t: abs(t - time))


def written_event(event: Event) -> Event:
    shift = event.display_octaves
    if not shift:
        return event
    return replace(
        event,
        display_octaves=0,
        pitches=[replace(p, octave=p.octave - shift) for p in event.pitches],
        grace_before=[replace(p, octave=p.octave - shift) for p in event.grace_before],
        grace_after=[replace(p, octave=p.octave - shift) for p in event.grace_after],
    )


def mask_commands(
    line: str, measure: Measure, anchors: list[TextAnchor], line_offset: int
) -> str:
    """Keep source positions stable when searching for notes next to octave signs."""
    blocks = sorted(
        (b for b in measure.text_blocks if sign_for(b)),
        key=lambda b: (b.direction_lane, b.start or 0),
    )
    if not blocks:
        return line
    marks = (m for m in re.finditer(r"[^ |&]+", line) if RANGE_TOKEN.fullmatch(m[0]))
    chars = list(line)
    for block, match in zip(blocks, marks, strict=False):
        chars[match.start() : match.end()] = " " * len(match[0])
        for source in block.direction_sources:
            anchors.append(
                TextAnchor(
                    source_id=source,
                    role=block.direction_kind or "wedge",
                    start_utf16=line_offset + match.start(),
                    end_utf16=line_offset + match.end(),
                )
            )
    return "".join(chars)
