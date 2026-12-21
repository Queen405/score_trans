from __future__ import annotations

from dataclasses import replace

from ..models.common.types import AccidentalMode
from ..models.score import JianpuScore, Measure
from .notation.endings import ending_spans
from .parse.jianpu_text import parse_jianpu, parse_jianpu_score, parse_jianpu_scores
from .parse.validation.diagnostics import require_exportable_lyrics
from .parse.jianpu_text import parse_jianpu_parts
from .parse.musicxml import musicxml_to_scores
from .playback.playback_timeline import score_parts
from .write.jianpu_text import scores_to_jianpu_text
from .write.musicxml import scores_to_musicxml

__all__ = [
    "jianpu_to_musicxml",
    "musicxml_to_jianpu",
    "normalize_jianpu_text",
    "parse_jianpu",
    "parse_jianpu_musicxml_scores",
    "parse_jianpu_score",
    "parse_jianpu_scores",
    "scores_to_jianpu_text",
]


def musicxml_to_jianpu(
    xml_text: str,
    *,
    accidental_mode: AccidentalMode = "auto",
) -> str:
    return scores_to_jianpu_text(
        musicxml_to_scores(xml_text), accidental_mode=accidental_mode
    )


def jianpu_to_musicxml(text: str, title: str | None = None) -> str:
    scores = parse_jianpu_musicxml_scores(text, title=title)
    return scores_to_musicxml(scores, title=title)


def parse_jianpu_musicxml_scores(
    text: str, *, title: str | None = None
) -> list[JianpuScore]:
    parsed = parse_jianpu_parts(text, title=title)
    if not parsed:
        raise ValueError("没有可导出的乐谱小节")
    require_exportable_lyrics(text, parsed)
    pages = [part.score for part in parsed]
    return [_join_part_pages(part) for part in score_parts(pages)]


def _join_part_pages(pages: list[JianpuScore]) -> JianpuScore:
    first_page = pages[0]
    if len(pages) == 1:
        return first_page

    measures: list[Measure] = []
    for index, page in enumerate(pages):
        page_measures = page.measures
        if index and page_measures and page.text_blocks:
            first_measure = page_measures[0]
            page_measures = [
                replace(
                    first_measure,
                    text_blocks=[
                        *(block for block in page.text_blocks if block.role != "title"),
                        *first_measure.text_blocks,
                    ],
                ),
                *page_measures[1:],
            ]
        measures.extend(page_measures)

    # A later ending can close an open ending on a previous page implicitly.
    for span in ending_spans(measures):
        last_measure = measures[span.stop]
        if last_measure.ending_stop is None and last_measure.ending_discontinue is None:
            measures[span.stop] = replace(last_measure, ending_stop=span.number)

    return replace(first_page, measures=measures)


def normalize_jianpu_text(
    text: str,
    *,
    title: str | None = None,
    accidental_mode: AccidentalMode = "auto",
) -> str:
    parsed = parse_jianpu_scores(text, title=title)
    if not parsed:
        return text
    return scores_to_jianpu_text(
        parsed,
        accidental_mode=accidental_mode,
    )
