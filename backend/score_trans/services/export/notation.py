"""可编辑简谱的播放映射与 MusicXML 导出。"""

from __future__ import annotations
from ...domain.parse.notation_types import ParsedJianpuPart

import hashlib
from pathlib import Path

from ...domain.parse.validation.diagnostics import require_exportable_lyrics
from ...domain.jianpu import parse_jianpu_musicxml_scores
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...models.common.errors import JianpuValidationError
from ...models.export.schemas import (
    ExportMidiTextRequest,
    ExportMusicXmlTextRequest,
    MutedPlaybackLane,
)
from ...models.playback import PlaybackTextSource
from ...models.score import JianpuScore
from ...services.export.export_service import (
    ExportService,
)
from ...utils.jianpu_pages import PAGE_MARKER_RE


def prepare_playback(
    req: ExportMidiTextRequest,
) -> tuple[list[JianpuScore], PlaybackTextSource, list[MutedPlaybackLane]]:
    """按文档还原 MIDI 时间轴与 UTF-16 位置。试听可静音错误声线，正式导出拒绝修复。"""
    parts = _playback_parts(req)
    muted: list[MutedPlaybackLane] = []
    if any(part.playback_muted_lanes for part in parts):
        _collect_muted(req, parts, muted)
    source = PlaybackTextSource(
        hashlib.sha256(req.jianpu_text.encode("utf-8")).hexdigest()
    )
    bom_offset = len(req.jianpu_text) - len(req.jianpu_text.lstrip("﻿"))
    for part in parts:
        _map_events(part, source, bom_offset)
    return [part.score for part in parts], source, muted


def write_musicxml_text(
    req: ExportMusicXmlTextRequest, output_path: Path, exporter: ExportService
) -> None:
    scores = parse_jianpu_musicxml_scores(req.jianpu_text, title=req.title)
    first_score = scores[0] if scores else JianpuScore()
    exporter.export_musicxml_scores(
        scores,
        output_path,
        title=first_score.title,
    )


def _playback_parts(req: ExportMidiTextRequest) -> list[ParsedJianpuPart]:
    try:
        parts = parse_jianpu_parts(req.jianpu_text, title=req.title)
    except JianpuValidationError:
        if not req.playback_preview:
            raise
        parts = parse_jianpu_parts(
            req.jianpu_text, title=req.title, recover_playback=True
        )
        if not any(part.playback_muted_lanes for part in parts):
            # A failed strict parse must never become an unreported repair.
            raise
    if not req.playback_preview:
        require_exportable_lyrics(req.jianpu_text, parts)
    return parts


def _muted_lanes(
    part: ParsedJianpuPart,
    rank: int,
    page_offsets: list[tuple[int, int]],
    muted: list[MutedPlaybackLane],
) -> None:
    for index, lanes in sorted(part.playback_muted_lanes.items()):
        measure = part.score.measures[index]
        page = next(
            (
                number
                for offset, number in reversed(page_offsets)
                if offset <= (measure.source_start_utf16 or 0)
            ),
            part.page_index + 1,
        )
        for lane in sorted(lanes):
            muted.append(
                MutedPlaybackLane(
                    page=page,
                    part=rank,
                    part_name=part.part_name,
                    measure=part.measure_number_base
                    + int(part.score.measures[index].display_number)
                    - 1,
                    lane=lane,
                )
            )


def _collect_muted(
    req: ExportMidiTextRequest,
    parts: list[ParsedJianpuPart],
    muted: list[MutedPlaybackLane],
) -> None:
    normalized = req.jianpu_text.lstrip("﻿")
    page_offsets = [
        (
            len(normalized[: marker.start()].encode("utf-16-le")) // 2,
            int(marker["number"]),
        )
        for marker in PAGE_MARKER_RE.finditer(normalized)
    ]
    page_parts: dict[int, int] = {}
    for part in parts:
        rank = page_parts.get(part.page_index, 0) + 1
        page_parts[part.page_index] = rank
        _muted_lanes(part, rank, page_offsets, muted)


def _map_events(
    part: ParsedJianpuPart, source: PlaybackTextSource, bom_offset: int
) -> None:
    for measure in part.score.measures:
        for event in measure.events:
            if (
                event.source_start_utf16 is not None
                and event.source_end_utf16 is not None
            ):
                base = part.body_start_utf16 + bom_offset
                source.event_ranges[id(event)] = (
                    base + event.source_start_utf16,
                    base + event.source_end_utf16,
                )
