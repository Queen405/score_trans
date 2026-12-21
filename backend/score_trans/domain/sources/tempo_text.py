from __future__ import annotations
from .source_ids import _event_source_ids
from ...models.score import Measure
import re
from fractions import Fraction
from ...models.provenance.schemas import (
    SourceTextAttachment,
    TextPlacementAnchor,
)
from ...models.score import JianpuScore
from ..parse.notation_types import MAX_TEMPO, MIN_TEMPO


_OCR_METRONOME = re.compile(r"(♩|♪|𝅗𝅥|[Jj])([.·]?)\s*=\s*([0-9]{1,3})")


_OCR_TEMPO_TRANSLATION = str.maketrans("𝅘𝅥𝅘𝅥𝅮＝．０１２３４５６７８９", "♩♪=.0123456789")


_OCR_BPM = re.compile(r"(?:tempo\s*[:=]\s*([0-9]{1,3})|([0-9]{1,3})\s*bpm)", re.I)


def _located_tempos(
    scores: list[JianpuScore],
    attachments: list[SourceTextAttachment],
    source_prefix: str = "",
) -> list[tuple[SourceTextAttachment, int, int]]:
    measure_starts = _tempo_sources(scores, source_prefix)
    located = []
    unlocated = []
    for item in attachments:
        if (
            item.role not in {"expression", "other"}
            or (tempo := parse_ocr_tempo(item.text)) is None
        ):
            continue
        anchor = item.anchor
        if anchor.source_id in measure_starts:
            located.append((item, measure_starts[anchor.source_id], tempo))
        elif _at_page_start(anchor):
            located.append((item, 0, tempo))
        elif (
            item.source_bbox is None
            and anchor.kind == "source_relative"
            and not item.text.lstrip().lower().startswith("j")
        ):
            unlocated.append((item, 0, tempo))
    return _choose_tempos(located, unlocated)


def parse_ocr_tempo(text: str) -> int | None:
    normalized = text.translate(_OCR_TEMPO_TRANSLATION).strip()
    metronome = _OCR_METRONOME.fullmatch(normalized)
    if metronome:
        unit, dotted, rate = metronome.groups()
        scale = {"♪": Fraction(1, 2), "𝅗𝅥": Fraction(2)}.get(unit, Fraction(1))
        tempo = int(rate) * scale * (Fraction(3, 2) if dotted else 1)
    elif bpm := _OCR_BPM.fullmatch(normalized):
        tempo = Fraction(int(bpm[1] or bpm[2]))
    else:
        return None
    if tempo.denominator == 1 and MIN_TEMPO <= tempo <= MAX_TEMPO:
        return int(tempo)
    return None


def _declare_tempo(
    measures: list[Measure], parts: list[JianpuScore], index: int, active: int
) -> None:
    for measure in measures:
        measure.tempo_declared = True
    if index == 0:
        for score in parts:
            score.tempo = active


def _apply_tempos(
    parts: list[JianpuScore], positioned: dict[int, set[int]]
) -> int | None:
    active: int | None = None
    for index in range(max(len(score.measures) for score in parts)):
        measures = [
            score.measures[index] for score in parts if index < len(score.measures)
        ]
        candidates = positioned.get(index, set())
        if any(measure.tempo_declared for measure in measures):
            active = None
        elif len(candidates) == 1:
            (active,) = candidates
            _declare_tempo(measures, parts, index, active)
        if active is not None:
            for measure in measures:
                measure.tempo = active
    return active


def _tempo_sources(scores: list[JianpuScore], source_prefix: str) -> dict[str, int]:
    measure_starts = {
        source_id.removeprefix(source_prefix): index
        for score in scores
        for index, measure in enumerate(score.measures)
        for source_id in _event_source_ids(
            event for event in measure.events if event.start == 0
        )
    }
    return measure_starts


def _at_page_start(anchor: TextPlacementAnchor) -> bool:
    return anchor.kind == "score_start" or (
        anchor.kind == "source_relative"
        and anchor.relative_y is not None
        and anchor.relative_y <= 0.25
    )


def _choose_tempos(
    located: list[tuple[SourceTextAttachment, int, int]],
    unlocated: list[tuple[SourceTextAttachment, int, int]],
) -> list[tuple[SourceTextAttachment, int, int]]:
    return (
        unlocated
        if not located and len({tempo for _, _, tempo in unlocated}) == 1
        else located
    )
