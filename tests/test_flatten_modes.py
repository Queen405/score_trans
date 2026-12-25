"""flatten 在 MusicXML、纯文本与渲染入口采用同一合并语义。"""

from __future__ import annotations

from score_trans.domain.notation.render_notation import display_voices
from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)


def _xml(lower_duration: int = 1) -> str:
    upper = "".join(
        f"<note><pitch><step>{step}</step><octave>4</octave></pitch>"
        f"<duration>1</duration><voice>1</voice><type>quarter</type></note>"
        for step in ("C", "D", "E", "F")
    )
    lower_kind = "half" if lower_duration == 2 else "quarter"
    lower = "".join(
        f"<note><pitch><step>{step}</step><octave>3</octave></pitch>"
        f"<duration>{lower_duration}</duration><voice>2</voice><type>{lower_kind}</type></note>"
        for step in (("C", "G") if lower_duration == 2 else ("C", "D", "E", "F"))
    )
    return (
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>P</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>1</divisions>'
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        f"{upper}<backup><duration>4</duration></backup>{lower}"
        "</measure></part></score-partwise>"
    )


def _assert_no_overfull(text: str) -> None:
    score = parse_jianpu_score(text)
    assert not any(
        "超拍" in error
        for measure in score.measures
        for error in measure.validation_errors
    )


def test_flatten_merges_synchronous_musicxml_and_rendered_voices() -> None:
    source = musicxml_to_scores(_xml(), target_key="auto")

    flattened = scores_to_jianpu_document(source, polyphony_mode="flatten").text
    rendered = display_voices(source, "flatten")
    rendered_text = scores_to_jianpu_document(rendered, polyphony_mode="auto").text

    assert "&" not in flattened
    assert "[1+1,]" in flattened
    assert flattened == rendered_text
    _assert_no_overfull(flattened)


def test_flatten_keeps_mixed_rhythm_lanes_without_overfull_text() -> None:
    source = musicxml_to_scores(_xml(lower_duration=2), target_key="auto")

    flattened = scores_to_jianpu_document(source, polyphony_mode="flatten").text

    assert "&" in flattened
    _assert_no_overfull(flattened)


def test_flatten_plain_text_never_serializes_overlapping_lanes() -> None:
    source = parse_jianpu_score("1=C\n4/4\n1 2 3 4 & h1, h5, |")

    flattened = score_to_jianpu_text(source, polyphony_mode="flatten")

    assert "&" in flattened
    _assert_no_overfull(flattened)
