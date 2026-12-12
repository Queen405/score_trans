"""选出参与排版的小节文字，按歌词和注释确定归属。"""

from __future__ import annotations

from fractions import Fraction

from ....models.score import (
    Measure,
    TextBlock,
)


def _measure_text_blocks(measure: Measure) -> list[TextBlock]:
    event_dynamics = {event.dynamic for event in measure.events if event.dynamic}
    blocks = [
        block
        for block in measure.text_blocks
        if block.text
        and block.bbox is None
        and block.role != "measure_number"
        and block.direction_kind != "metronome"
        and not (
            block.direction_kind == "wedge"
            and block.direction_attributes.get("type") in {"stop", "continue"}
        )
        and not (block.role == "expression" and block.text in event_dynamics)
    ]
    lyric_anchors = {
        (block.text, block.lyric_verse or 1, block.start or Fraction(0))
        for block in blocks
        if block.role == "lyric"
    }
    for event in measure.events:
        lyrics = dict(event.lyrics)
        if event.lyric and 1 not in lyrics:
            lyrics[1] = event.lyric
        if event.kind != "note":
            continue
        for verse, text in lyrics.items():
            event_start = event.start or Fraction(0)
            event_end = event_start + event.duration
            already_positioned = any(
                block.role == "lyric"
                and block.text == text
                and (block.lyric_verse or 1) == verse
                and (
                    (block.start or Fraction(0)) == event_start
                    or (
                        block.duration is not None
                        and event_start <= (block.start or Fraction(0)) < event_end
                    )
                )
                for block in blocks
            )
            if already_positioned:
                continue
            anchor = (text, verse, event_start)
            if anchor in lyric_anchors:
                continue
            blocks.append(
                TextBlock(
                    text=text,
                    role="lyric",
                    measure_number=measure.display_number,
                    start=event_start,
                    lyric_verse=verse,
                    duration=None,
                )
            )
            lyric_anchors.add(anchor)
    return blocks
