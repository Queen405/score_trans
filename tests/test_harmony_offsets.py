"""和弦起点的小节边界与 MusicXML offset 回归。"""

from __future__ import annotations

from fractions import Fraction

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.utils.warnings import collect_warnings


def _xml(harmony: str, leading_note: bool = False) -> str:
    note = (
        "<note><pitch><step>C</step><octave>4</octave></pitch>"
        "<duration>4</duration><type>quarter</type></note>"
        if leading_note
        else ""
    )
    remaining = 12 if leading_note else 16
    return f"""<score-partwise><part-list><score-part id="P1"><part-name>P</part-name>
    </score-part></part-list><part id="P1"><measure number="1"><attributes>
    <divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
    </attributes>{note}{harmony}<note><pitch><step>C</step><octave>4</octave></pitch>
    <duration>{remaining}</duration><type>{"dotted-half" if leading_note else "whole"}</type>
    </note></measure></part></score-partwise>"""


def _harmony(step: str, offset: int) -> str:
    return (
        f"<harmony><root><root-step>{step}</root-step></root><kind>major</kind>"
        f"<offset>{offset}</offset></harmony>"
    )


@pytest.mark.parametrize(
    ("offset", "kept"), [(0, True), (16, False), (20, False), (-4, False)]
)
def test_harmony_offset_must_stay_inside_measure(offset: int, kept: bool) -> None:
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(_xml(_harmony("C", offset)), target_key="auto")
    blocks = [
        block for block in scores[0].measures[0].text_blocks if block.role == "chord"
    ]
    assert bool(blocks) is kept
    assert bool([w for w in warnings if w.key == "warning.harmonyOffset"]) is not kept
    text = scores_to_jianpu_text(scores)
    assert parse_jianpu_score(text).measures


def test_negative_offset_can_move_harmony_to_valid_earlier_position() -> None:
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(
            _xml(_harmony("G", -4), leading_note=True), target_key="auto"
        )
    block = next(
        block for block in scores[0].measures[0].text_blocks if block.role == "chord"
    )
    assert block.text == "G"
    assert block.start == Fraction(0)
    assert not [w for w in warnings if w.key == "warning.harmonyOffset"]


def test_chord_at_measure_barline_is_rejected() -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score("1=C\n4/4\nw1 |\n/C: w{C} {G} /")
