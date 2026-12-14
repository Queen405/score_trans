"""组织整份简谱的分页、分谱和 UTF-16 来源区间。"""

from __future__ import annotations

import hashlib
import json
import logging
from itertools import groupby

from ...models.common.types import (
    AccidentalMode,
    PolyphonyMode,
)
from ...models.provenance.entities import JianpuDocument
from ...models.provenance.schemas import TextAnchor
from ...models.score import DEFAULT_TEMPO, JianpuScore
from ...utils.warnings import localized_warning
from ..voices import (
    VoicePlan,
    is_grand_staff_name,
    preserve_voice_scores,
    split_staff_name,
)
from .emission_lanes import serializable_score
from .notation_body import _score_to_jianpu_text
from .octave_ranges import prepare_octave_ranges
from .part_groups import group_suffixes
from .text_anchors import _text_anchors, _text_anchors_raw, _utf16_offset
from .wedges import writable_wedges

logger = logging.getLogger(__name__)


def score_to_jianpu_text(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:
    return score_to_jianpu_document(
        score, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
    ).text


def score_to_jianpu_document(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> JianpuDocument:
    if polyphony_mode == "preserve":
        return scores_to_jianpu_document(
            [score], accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
        )
    prepared = serializable_score(writable_wedges([[score]])[0][0])
    prepare_octave_ranges([prepared], polyphony_mode)
    text = _score_to_jianpu_text(
        prepared,
        accidental_mode=accidental_mode,
        polyphony_mode=polyphony_mode,
    )
    return JianpuDocument(
        text=text,
        anchors=_text_anchors(
            prepared,
            text,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
        ),
        text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def scores_to_jianpu_text(
    scores: list[JianpuScore],
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:
    return scores_to_jianpu_document(
        scores, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
    ).text


def _resolve_multi_voice(
    scores: list[JianpuScore], polyphony_mode: PolyphonyMode
) -> list[JianpuScore]:
    """flatten 模式下的同声部多 voice 处理：拍平为单声部输出并警告。

    Audiveris 等 OMR 常把单声部旋律伪拆成多个 voice（甚至用 ``<backup>``
    造成时间重叠），硬拦截会阻断整个识别流程，故沿用「拍平」行为：由
    ``_events_grouped_by_voice`` 按 voice 分组排序后输出单声部文本，同时
    通过警告日志提示真复调可能丢失信息。auto 模式按小节输出 ``&``；preserve 模式每条声线单独成行。
    """
    if polyphony_mode != "flatten":
        return scores
    for score in scores:
        voices = _collect_voices(score)
        if len(voices) > 1:
            name = score.part_name or f"声部{score.part_index + 1}"
            localized_warning(
                logger,
                "warning.flatten",
                "声部「%s」包含 %d 个 voice，flatten 模式下已拍平为单声部输出（真复调可能有损）；若需无损请使用 polyphony_mode=auto/preserve。",
                part=name,
                count=len(voices),
            )
    return scores


def _collect_voices(score: JianpuScore) -> set[str]:
    voices: set[str] = set()
    for measure in score.measures:
        for event in measure.events:
            if event.kind in ("note", "rest") and event.voice:
                voices.add(event.voice.strip())
    return voices


def scores_to_jianpu_document(
    scores: list[JianpuScore],
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
    source_tempos_only: bool = False,
    reset_source_tempo: bool = False,
    voice_plan: VoicePlan | None = None,
    group_markers: list[str] | None = None,
) -> JianpuDocument:
    if not scores:
        return score_to_jianpu_document(
            JianpuScore(),
            accidental_mode=accidental_mode,
            polyphony_mode="auto",
        )

    scores, polyphony_mode = _prepare_scores(
        scores, polyphony_mode, voice_plan, group_markers is None
    )
    if source_tempos_only:
        _source_tempos(scores, reset_source_tempo)
    suffixes = group_suffixes(scores) if group_markers is None else group_markers
    return _assemble(scores, suffixes, accidental_mode, polyphony_mode)


def _prepare_scores(
    scores: list[JianpuScore],
    polyphony_mode: PolyphonyMode,
    voice_plan: VoicePlan | None,
    standalone: bool,
) -> tuple[list[JianpuScore], PolyphonyMode]:
    if polyphony_mode == "preserve":
        scores = preserve_voice_scores(scores, voice_plan=voice_plan)
        polyphony_mode = "auto"
    scores = _resolve_multi_voice(scores, polyphony_mode)
    if standalone:
        pages = [list(row) for _, row in groupby(scores, key=lambda s: s.page_index)]
        scores = [s for row in writable_wedges(pages) for s in row]
    scores = [serializable_score(score) for score in scores]
    prepare_octave_ranges(scores, polyphony_mode)
    return scores, polyphony_mode


def _source_tempos(scores: list[JianpuScore], reset_source_tempo: bool) -> None:
    for part_index, score in enumerate(scores):
        for measure in score.measures:
            if part_index or not measure.tempo_declared:
                measure.tempo = None
        score.tempo = score.measures[0].tempo if score.measures else None
        if not part_index and score.tempo is None and reset_source_tempo:
            score.tempo = DEFAULT_TEMPO


def _assemble(
    scores: list[JianpuScore],
    suffixes: list[str],
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode,
) -> JianpuDocument:
    has_page_info = _has_pages(scores)
    part_anchors: list[list[TextAnchor]] = []
    part_offsets: list[int] = []
    source_staves, source_parts_by_name = _staff_names(scores)
    full_text = ""
    current_page_index = -1
    part_in_page = 0
    for index, score in enumerate(scores):
        part_text = _score_to_jianpu_text(
            score, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
        )
        part_anchors.append(
            _text_anchors_raw(
                score,
                part_text,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
            )
        )
        if has_page_info and score.page_index != current_page_index:
            for skipped in range(current_page_index + 1, score.page_index):
                full_text += _empty_page_header(scores[0], skipped) + "\n"
            full_text += (
                _page_header(score.page_index, score.page_input_file_name) + "\n"
            )
            current_page_index = score.page_index
            part_in_page = 0
        part_in_page += 1
        name = _part_name(score, source_staves, source_parts_by_name)
        encoded_name = json.dumps(name, ensure_ascii=False)
        marker = f"// @part {part_in_page} name={encoded_name}{suffixes[index]}"
        full_text += marker + "\n"
        part_offsets.append(len(full_text))
        full_text += part_text
        if index < len(scores) - 1:
            full_text += "\n"
    if has_page_info:
        for skipped in range(current_page_index + 1, scores[0].page_count):
            full_text += "\n" + _empty_page_header(scores[0], skipped)
    return _anchored_document(full_text, part_offsets, part_anchors)


def _part_name(
    score: JianpuScore,
    source_staves: dict[tuple[int, str], set[str]],
    source_parts_by_name: dict[tuple[int, str], set[str]],
) -> str:
    name, existing_staff = split_staff_name(score.part_name)
    staff = score.part_staff
    if existing_staff:
        name = score.part_name
    elif (
        staff
        and staff.isdigit()
        and (
            not score.musicxml_part_id
            or len(source_staves.get((score.page_index, score.musicxml_part_id), ()))
            > 1
        )
    ):
        name = f"{name} (staff {staff})"
    elif (
        len(
            source_parts_by_name.get(
                (score.page_index, " ".join(name.casefold().split())), ()
            )
        )
        > 1
    ):
        # Keep two separately imported same-named performers distinguishable.
        name = f"{name} (staff 1)"
    return name


def _anchored_document(
    full_text: str, part_offsets: list[int], part_anchors: list[list[TextAnchor]]
) -> JianpuDocument:
    all_anchors: list[TextAnchor] = []
    for index, anchors in enumerate(part_anchors):
        offset = part_offsets[index]
        for anchor in anchors:
            anchor.start_utf16 += offset
            anchor.end_utf16 += offset
            all_anchors.append(anchor)

    for anchor in all_anchors:
        anchor.start_utf16 = _utf16_offset(full_text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(full_text, anchor.end_utf16)
    all_anchors.sort(key=lambda a: (a.start_utf16, a.end_utf16))

    return JianpuDocument(
        text=full_text,
        anchors=all_anchors,
        text_hash=hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
    )


def _staff_names(
    scores: list[JianpuScore],
) -> tuple[dict[tuple[int, str], set[str]], dict[tuple[int, str], set[str]]]:
    source_staves: dict[tuple[int, str], set[str]] = {}
    source_parts_by_name: dict[tuple[int, str], set[str]] = {}
    for score in scores:
        if score.musicxml_part_id and score.part_staff:
            source_staves.setdefault(
                (score.page_index, score.musicxml_part_id), set()
            ).add(score.part_staff)
        if score.musicxml_part_id and is_grand_staff_name(score.part_name):
            name, _ = split_staff_name(score.part_name)
            source_parts_by_name.setdefault(
                (score.page_index, " ".join(name.casefold().split())), set()
            ).add(score.musicxml_part_id)

    return source_staves, source_parts_by_name


def _empty_page_header(first: JianpuScore, index: int) -> str:
    names = first.source_page_names
    return _page_header(index, names[index] if index < len(names) else "")


def _page_header(index: int, name: str) -> str:
    suffix = f" name={json.dumps(name, ensure_ascii=False)}" if name else ""
    return f"// @page {index + 1}{suffix}"


def _has_pages(scores: list[JianpuScore]) -> bool:
    return scores[0].page_count > 1 or any(s.page_input_file_name for s in scores)
