"""按声部内的歌词段落和时值写出歌词块，保留空拍。"""

from __future__ import annotations
from ....models.score import Event

from fractions import Fraction

from ....models.score import JianpuScore, Measure, TextBlock
from ...notation.jianpu_tokens import DURATION_PREFIXES


def _lyric_timing_tokens(duration: Fraction, text: str | None = None) -> list[str]:
    if (duration * DURATION_PREFIXES["ddddd"].denominator).denominator != 1:
        body = "0" if text is None else f"{{{text}}}"
        return [f"{duration.numerator}/{duration.denominator}${body}$"]
    remaining = duration
    prefixes = sorted(
        [("", Fraction(1)), *DURATION_PREFIXES.items()],
        key=lambda item: item[1],
        reverse=True,
    )
    tokens: list[str] = []
    while remaining > 0:
        candidate = next(
            ((prefix, value) for prefix, value in prefixes if value <= remaining),
            None,
        )
        if candidate is None:
            raise ValueError(f"无法用歌词时值前缀精确表示时值：{duration}")
        prefix, value = candidate
        _lyric_token(tokens, text, prefix)
        remaining -= value
    return tokens


def _lyric_blocks(measure: Measure) -> list[TextBlock]:
    blocks = [
        block
        for block in measure.text_blocks
        if block.role == "lyric" and block.bbox is None
    ]
    positions = {
        (block.text, block.start or Fraction(0), block.lyric_verse or 1)
        for block in blocks
    }
    words = {block.text for block in blocks}
    for event in measure.events:
        if event.kind == "rest":
            continue
        _verse_blocks(event, measure, positions, words, blocks)

        _plain_lyric(event, measure, positions, words, blocks)

    return blocks


def _verse_text(measure_blocks: list[TextBlock], verse: int) -> str:
    blocks = sorted(
        (b for b in measure_blocks if (b.lyric_verse or 1) == verse),
        key=lambda b: b.start or Fraction(0),
    )
    return _timed_verse_text(blocks) if blocks else "0"


def _timed_verse_text(blocks: list[TextBlock]) -> str:
    if all(block.duration is None for block in blocks):
        return " ".join(block.text for block in blocks)
    cursor = Fraction(0)
    tokens: list[str] = []
    for block in blocks:
        start = block.start or Fraction(0)
        if start > cursor:
            tokens.extend(_lyric_timing_tokens(start - cursor))
        duration = block.duration or Fraction(1)
        tokens.extend(_lyric_timing_tokens(duration, block.text))
        cursor = start + duration

    return " ".join(tokens)


def lyric_text(score: JianpuScore) -> str:
    measures = [_lyric_blocks(measure) for measure in score.measures]
    verses = sorted({b.lyric_verse or 1 for blocks in measures for b in blocks})
    if not verses:
        return ""
    lines = [
        " & ".join(_verse_text(blocks, verse) for verse in range(1, max(verses) + 1))
        for blocks in measures
    ]
    return f"/L: {' | '.join(lines)}/"


def _lyric_token(tokens: list[str], text: str | None, prefix: str) -> None:
    is_first_with_text = not tokens and text is not None
    token_text = text if is_first_with_text else "0"
    # ASCII 歌词用花括号语法（h{Twinkle}），避免重新解析时被英文保护
    # 规则吞掉时值前缀。中文歌词可以直接接在前缀后（q春）。
    if (
        prefix
        and is_first_with_text
        and not (len(token_text) == 1 and "一" <= token_text <= "鿿")
    ):
        tokens.append(f"{prefix}{{{token_text}}}")
    else:
        tokens.append(f"{prefix}{token_text}")


def _verse_blocks(
    event: Event,
    measure: Measure,
    positions: set[tuple[str, Fraction, int]],
    words: set[str],
    blocks: list[TextBlock],
) -> None:
    for verse, lyric in event.lyrics.items():
        key = (lyric, event.start or Fraction(0), verse)
        if key in positions:
            continue
        positions.add(key)
        words.add(lyric)
        blocks.append(
            TextBlock(
                text=lyric,
                role="lyric",
                measure_number=measure.display_number,
                start=event.start,
                lyric_verse=verse,
                duration=None,
            )
        )


def _plain_lyric(
    event: Event,
    measure: Measure,
    positions: set[tuple[str, Fraction, int]],
    words: set[str],
    blocks: list[TextBlock],
) -> None:
    if (
        event.kind == "note"
        and event.lyric
        and not event.lyrics
        and event.lyric not in words
    ):
        words.add(event.lyric)
        positions.add((event.lyric, event.start or Fraction(0), 1))
        blocks.append(
            TextBlock(
                text=event.lyric,
                role="lyric",
                measure_number=measure.display_number,
                start=event.start,
                lyric_verse=1,
                duration=event.duration,
            )
        )
