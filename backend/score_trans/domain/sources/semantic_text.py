from __future__ import annotations
import re


from ...models.score import JianpuScore, TextBlock


_NORMALIZE_TEXT = re.compile(r"[\s，。、“”‘’：:；;,.!?！？（）()【】\[\]]+")


def _semantic_texts(score: JianpuScore) -> dict[str, object]:
    lyrics = [
        normalized
        for measure in score.measures
        for event in measure.events
        if event.lyric and (normalized := _normalize(event.lyric))
    ]
    expressions = {
        normalized
        for measure in score.measures
        for event in measure.events
        if event.dynamic and (normalized := _normalize(event.dynamic))
    }
    _block_texts(score, lyrics, expressions)
    return {
        "title": _normalize(score.title) if score.title else "",
        "lyrics": set(lyrics),
        "lyric_stream": "".join(lyrics),
        "expressions": expressions,
    }


def _duplicates_semantic_text(block: TextBlock, semantic: dict[str, object]) -> bool:
    text = _normalize(block.text)
    if not text:
        return True
    if block.role == "title":
        return text == semantic["title"]
    if block.role == "lyric":
        lyrics = semantic["lyrics"]
        stream = semantic["lyric_stream"]
        return text in lyrics or text in stream
    if block.role == "expression":
        return text in semantic["expressions"]
    return False


def _normalize(text: str) -> str:
    return _NORMALIZE_TEXT.sub("", text).casefold()


def _block_texts(score: JianpuScore, lyrics: list[str], expressions: set[str]) -> None:
    for block in [
        *score.text_blocks,
        *(block for measure in score.measures for block in measure.text_blocks),
    ]:
        if block.bbox is not None or not block.text:
            continue
        normalized = _normalize(block.text)
        if block.role == "lyric":
            lyrics.append(normalized)
        elif block.role == "expression":
            expressions.add(normalized)
