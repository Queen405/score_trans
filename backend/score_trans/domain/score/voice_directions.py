from __future__ import annotations
from dataclasses import replace
from ...models.score import Measure, TextBlock
from ..notation.range_marks import OCTAVES


def _is_voice_lyric(block: TextBlock, index: int, voice: str) -> bool:
    return block.direction_voice == voice or (
        block.direction_voice is None and index == 0
    )


def _split_directions(measure: Measure, index: int, voice: str) -> list[TextBlock]:
    """音符声线拆为单独分谱后，范围记号改用新分谱的第一声线。"""
    blocks = []
    for block in measure.text_blocks:
        if block.direction_kind in {"wedge", "octave-shift"}:
            if block.direction_voice == voice or (
                block.direction_voice is None and index == 0
            ):
                blocks.append(replace(block, direction_lane=1, direction_voice="1"))
        elif block.role == "lyric" and _is_voice_lyric(block, index, voice):
            blocks.append(replace(block, direction_voice="1"))
        elif index == 0 and block.role != "lyric":
            blocks.append(block)
    return blocks


def _assign_voice_ranges(row: Measure, source: Measure, index: int, voice: str) -> None:
    """无声线标识的原谱标记只绘制一次，其余行直接写实际音高。"""
    row.text_blocks = _split_directions(source, index, voice)
    row.ranges = [
        replace(seg, lane=1, voice="1")
        for seg in source.ranges
        if (seg.voice == voice if seg.voice else index == 0)
    ]
    octaves = [seg for seg in row.ranges if seg.sign in OCTAVES]
    for event in row.events:
        if event.display_octaves and not any(
            seg.start <= (event.start or 0) < seg.end for seg in octaves
        ):
            event.display_octaves = 0
