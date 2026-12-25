"""多声部歌词必须保留声部归属，并可严格校验和导出。"""

from __future__ import annotations

import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.models.score import JianpuScore


def _note(
    step: str,
    octave: int,
    duration: int,
    voice: int,
    words: list[tuple[int, str]] | None = None,
) -> str:
    kind = "half" if duration == 8 else "quarter"
    lyrics = "".join(
        f'<lyric number="{number}"><text>{text}</text></lyric>'
        for number, text in words or []
    )
    return (
        f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration><voice>{voice}</voice><type>{kind}</type>"
        f"{lyrics}</note>"
    )


def _xml(upper: str, lower: str) -> str:
    return (
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Choir</part-name></score-part>'
        '</part-list><part id="P1"><measure number="1">'
        "<attributes><divisions>4</divisions><key><fifths>0</fifths></key>"
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        f"{upper}<backup><duration>16</duration></backup>{lower}"
        "</measure></part></score-partwise>"
    )


def _lyric_events(score: JianpuScore) -> list[tuple]:
    return [
        (
            event.start,
            event.duration,
            event.lyric,
            event.lyrics,
            tuple((pitch.degree, pitch.octave) for pitch in event.pitches),
        )
        for measure in score.measures
        for event in measure.events
        if event.kind == "note" and event.pitches
    ]


def _assert_valid_roundtrip(text: str) -> list[JianpuScore]:
    issues, _, warnings = validate_jianpu_document(text, check_measure_durations=True)
    assert not [issue for issue in [*issues, *warnings] if issue.severity == "error"]
    scores = parse_jianpu_scores(text)
    exported = jianpu_to_musicxml(text)
    restored = musicxml_to_scores(exported, target_key="auto")
    assert [_lyric_events(score) for score in restored] == [
        _lyric_events(score) for score in scores
    ]
    return scores


@pytest.mark.parametrize("mode", ["auto", "preserve"])
def test_only_second_voice_lyrics_stay_on_second_voice(mode: str) -> None:
    upper = "".join(_note(step, 5, 4, 1) for step in ("C", "D", "E", "F"))
    lower = _note("C", 4, 8, 2, [(1, "低")]) + _note("G", 3, 8, 2, [(1, "声")])
    source = musicxml_to_scores(_xml(upper, lower), target_key="auto")

    text = scores_to_jianpu_text(source, polyphony_mode=mode)
    scores = _assert_valid_roundtrip(text)

    assert len(scores) == 2
    assert [event[2] for event in _lyric_events(scores[0])] == [None] * 4
    assert [event[2] for event in _lyric_events(scores[1])] == ["低", "声"]
    assert [event[0] for event in _lyric_events(scores[1])] == [0, 2]
    assert [event[4] for event in _lyric_events(scores[1])] == [
        ((1, 0),),
        ((5, -1),),
    ]


@pytest.mark.parametrize("mode", ["auto", "preserve"])
@pytest.mark.parametrize("lower_verse", [1, 2])
def test_each_voice_keeps_its_own_lyrics_and_verse(mode: str, lower_verse: int) -> None:
    upper_words = ["春", "风", "吹", "来"]
    lower_words = ["低", "声", "大", "地"]
    upper = "".join(
        _note(step, 5, 4, 1, [(1, word)])
        for step, word in zip(("C", "D", "E", "F"), upper_words, strict=True)
    )
    lower = "".join(
        _note(step, 4, 4, 2, [(lower_verse, word)])
        for step, word in zip(("C", "D", "E", "F"), lower_words, strict=True)
    )
    source = musicxml_to_scores(_xml(upper, lower), target_key="auto")

    text = scores_to_jianpu_text(source, polyphony_mode=mode)
    scores = _assert_valid_roundtrip(text)

    assert len(scores) == 2
    assert [event[2] for event in _lyric_events(scores[0])] == upper_words
    assert [event[3] for event in _lyric_events(scores[1])] == [
        {lower_verse: word} for word in lower_words
    ]
