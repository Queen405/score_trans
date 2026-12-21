from __future__ import annotations

import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...models.ai.schemas import (
    AiMeasureReviewRequest,
    AiMeasureReviewResponse,
    ReviewStatus,
)
from ...models.common.errors import AITranscriptionError, UserInputError
from ...models.common.messages import msg
from ...models.score import Measure
from ...utils.safe_xml import safe_xml_fromstring
from .core.protocols import VisionJianpuProvider
from .core.prompts import measure_review_prompt
from .providers._vision import OpenAICompatibleVisionTranscriber
from .reasoning import answer_only_chunks


@dataclass(slots=True)
class _Context:
    count: int
    clefs: dict[int, str]
    voices: dict[str, int]


def _context(xml: str, req: AiMeasureReviewRequest) -> _Context:
    root = safe_xml_fromstring(xml, allow_musicxml_doctype=True)
    bars = [
        m
        for p in root.findall("{*}part")
        if p.get("id") == req.part_id
        for m in p.findall("{*}measure")
    ]
    indices = [i for i, m in enumerate(bars) if m.get("number") == req.number]
    if len(indices) != 1:
        raise UserInputError(msg("issue.reviewXml"), "Ambiguous MusicXML measure")
    index = indices[0]
    current = bars[index]
    count = max(
        1, len({n.findtext("{*}staff", "1") for n in current.findall("{*}note")})
    )
    attributes = [
        attr for bar in bars[: index + 1] for attr in bar.findall("{*}attributes")
    ]
    clefs = {}
    for attrs in attributes:
        count = max(count, int(attrs.findtext("{*}staves", str(count))))
        for item in attrs.findall("{*}clef"):
            clefs[int(item.get("number", "1"))] = _clef_label(item)
    return _Context(count, clefs, _voice_counts(current))


def _clef_label(item: ET.Element) -> str:
    sign = item.findtext("{*}sign", "")
    line = item.findtext("{*}line", "")
    shift = item.findtext("{*}clef-octave-change", "0")
    return f"{sign}谱号第{line}线，八度偏移{shift}"


def _voice_counts(current: ET.Element) -> dict[str, int]:
    voices: dict[str, set[str]] = {}
    for note in current.findall("{*}note"):
        staff = note.findtext("{*}staff", "1")
        voices.setdefault(staff, set()).add(note.findtext("{*}voice", "1"))
    return {k: len(v) for k, v in voices.items()}


@dataclass(slots=True)
class _Staff:
    bar: Measure
    start: int
    text: str
    name: str
    number: int = 0
    instrument: str = "general"


def _staff_from_bar(bar: Measure, document: bytes, a: int, b: int, name: str) -> _Staff:
    raw = document[a * 2 : b * 2].decode("utf-16-le")
    match = re.fullmatch(r"([:|\s]*)([^|\n]+?)(?:\s*[:|]+(?:\*\d+)?)?\s*", raw)
    if not match or not match[2].strip():
        raise UserInputError(msg("issue.reviewMapping"), "Invalid measure body")
    return _Staff(bar, a + len(match[1]), match[2], name)


def _offsets_in_bar(offsets: set[int], start: int, end: int) -> set[int]:
    return {x for x in offsets if start <= x < end}


def _locate(req: AiMeasureReviewRequest, count: int) -> list[_Staff]:
    """A piano measure can span several non-contiguous Jianpu parts."""
    offsets = set(req.offsets)
    remaining = offsets.copy()
    document = req.document.encode("utf-16-le")
    found: list[_Staff] = []
    locations = set()
    error = UserInputError(msg("issue.reviewMapping"), "Ambiguous staff mapping")
    for part in parse_jianpu_parts(req.document, recover=True):
        for index, bar in enumerate(part.score.measures):
            a, b = bar.source_start_utf16, bar.source_end_utf16
            if a is None or b is None:
                continue
            hits = _offsets_in_bar(offsets, a, b)
            if not hits:
                continue
            staff = _staff_from_bar(bar, document, a, b, part.part_name)
            if not hits <= remaining:
                raise error
            remaining -= hits
            locations.add((part.page_index, index))
            staff.instrument = part.score.instrument_profile
            found.append(staff)
    if remaining or len(locations) != 1:
        raise error
    if len(found) > count:
        raise error
    return _staff_order(found, count)


def _staff_order(found: list[_Staff], count: int) -> list[_Staff]:
    found.sort(key=lambda staff: staff.start)
    for i, staff in enumerate(found, 1):
        named = re.search(r"staff (\d+)", staff.name)
        staff.number = int(named[1]) if named else i if len(found) == count else 0
    return found


def _response(
    staff: _Staff, status: ReviewStatus, change: str | None = None
) -> AiMeasureReviewResponse:
    return AiMeasureReviewResponse(
        start=staff.start,
        original_text=staff.text,
        result=change or staff.text,
        status=status,
    )


def _prompt(staff: _Staff, req: AiMeasureReviewRequest, context: _Context) -> str:
    bar = staff.bar
    target = (
        f"从上到下第{staff.number}个谱表"
        if context.count > 1 and staff.number
        else "图中目标谱表"
    )
    clef = context.clefs.get(staff.number, "按图判断谱号")
    if req.heads and (context.count == 1 or not staff.number):
        ys = [h.y for h in req.heads]
        target += f"，目标音头距图顶约{min(ys):.0f}至{max(ys):.0f}像素"
    voices = context.voices.get(str(staff.number), 1)
    if voices > 1:
        target += f"，底稿识别出{voices}条声线"
    return measure_review_prompt(
        {
            "STAFF": target,
            "CLEF": clef,
            "KEY": f"1={bar.source_key}",
            "METER": f"{bar.beats_per_measure}/{bar.beat_type}",
            "INSTRUMENT": staff.instrument,
            "DRAFT": staff.text,
        }
    )


def review_score_measure(
    req: AiMeasureReviewRequest, xml: str, provider: VisionJianpuProvider
) -> list[AiMeasureReviewResponse]:
    if not isinstance(provider, OpenAICompatibleVisionTranscriber):
        raise AITranscriptionError("Unsupported vision provider")
    context = _context(xml, req)
    staffs = _locate(req, context.count)
    return [_review_staff(staff, req, provider, context) for staff in staffs]


def _review_staff(
    staff: _Staff,
    req: AiMeasureReviewRequest,
    provider: OpenAICompatibleVisionTranscriber,
    context: _Context,
) -> AiMeasureReviewResponse:
    raw, finished = provider.review_measure(
        _prompt(staff, req, context), req.original_png, req.thinking, req.effort
    )
    answer = "".join(answer_only_chunks([raw])).strip()
    if not finished or not answer:
        return _response(staff, "incomplete", answer)
    if answer.upper() == "OK" or answer == "没问题" or answer == staff.text:
        return _response(staff, "clean")
    return _response(staff, "suggestion", answer)
