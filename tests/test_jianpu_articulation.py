from fractions import Fraction

import pytest
from score_trans.domain.jianpu import (
    normalize_jianpu_text,
    parse_jianpu_score,
)
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import score_to_jianpu_text


def test_brace_syntax_round_trip_preserves_duration() -> None:
    """parse → write → parse 保持英文歌词文字和时值不变。"""
    original = "1=C\n4/4\n1 2 3 4 |\n/L: h{Twinkle} q{star}/"
    score = parse_jianpu_score(original)
    text = score_to_jianpu_text(score)
    assert "h{Twinkle}" in text and "q{star}" in text
    restored = parse_jianpu_score(text)
    assert [
        (block.text, block.start, block.duration)
        for block in restored.measures[0].text_blocks
        if block.role == "lyric"
    ] == [
        ("Twinkle", Fraction(0), Fraction(2)),
        ("star", Fraction(2), Fraction(1, 2)),
    ]


def test_brace_syntax_backward_compat_preserves_old_words() -> None:
    """旧写法 hTwinkle 仍作为完整歌词，不应用时值。"""
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: hTwinkle qstar/")

    assert [
        (block.text, block.duration)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ] == [
        ("hTwinkle", Fraction(1)),
        ("qstar", Fraction(1)),
    ]


def test_malformed_brace_syntax_is_rejected() -> None:
    """花括号格式错误时报清晰错误。"""
    for malformed in ["h{Twinkle", "h{Twinkle}extra", "h{two words}", "h{}"]:
        with pytest.raises(JianpuSyntaxError, match="花括号"):
            parse_jianpu_score(f"1=C\n4/4\n1 2 3 4 |\n/L: {malformed}/")


def test_writer_emits_brace_syntax_for_ascii_lyrics_with_duration() -> None:
    """写出器对带时值的 ASCII 歌词使用花括号语法，中文保持旧格式。"""
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: h{Twinkle} q{star} & q春 s闪/")
    text = score_to_jianpu_text(score)
    last_line = text.splitlines()[-1]
    assert "h{Twinkle}" in last_line
    assert "q{star}" in last_line
    # 中文歌词继续使用旧格式（不带花括号）
    assert "q春" in last_line or "s闪" in last_line


def test_lyric_block_without_terminator_is_rejected() -> None:
    with pytest.raises(JianpuSyntaxError, match="缺少结束符"):
        parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: 春")


def test_parse_note_can_end_slur_and_start_tie() -> None:
    score = parse_jianpu_score("1=C\n4/4\n(1 2 3)~ | ~3 4 5 6 |")

    combined = score.measures[0].events[2]
    assert combined.slur_stop is True
    assert combined.tie_start is True
    assert score.measures[1].events[0].tie_stop is True


def test_writer_serializes_invalid_and_nested_slurs_as_one_balanced_span() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1) (2 (3 4) |")

    text = score_to_jianpu_text(score)

    assert text.splitlines()[-1] == "1 (2 3 4) |"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("$(1 2 3$ 4) |", "($123$ 4) |"),
        ("(1 $2 3 4)$ |", "(1 $234$) |"),
        ("(1 $2) (3$ 4) |", "(1 $2) (3$ 4) |"),
        ("(1 $2) (3 4)$ |", "(1 $2) (3 4$) |"),
    ],
)
def test_writer_moves_cross_tuplet_slur_parentheses_outside_group(
    source: str,
    expected: str,
) -> None:
    score = parse_jianpu_score(f"1=C\n4/4\n{source}")

    text = score_to_jianpu_text(score)

    assert text.splitlines()[-1] == expected
    assert parse_jianpu_score(text).measures


def test_measure_level_tremolo_shorthand_matches_expanded_marks() -> None:
    shorthand = parse_jianpu_score("1=C\n4/4\n(^l) q5 q1 q4 q5 h1'~ |")
    expanded = parse_jianpu_score("1=C\n4/4\n^l q5 ^l q1 ^l q4 ^l q5 ^l h1'~ |")

    assert [event.ornaments for event in shorthand.measures[0].events] == [
        event.ornaments for event in expanded.measures[0].events
    ]

    normalized = normalize_jianpu_text("1=C\n4/4\n(^l) q5 q1 q4 q5 h1'~ |")

    assert "(^l)" not in normalized
    assert normalized.count("^l") == 5


def test_measure_level_marks_apply_to_notes_and_chords_not_rests() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n(^l) (^.) (^>) (^r) (^f) 1 [1+3+5] 0 2 |\n1 2 3 4 |"
    )
    first_measure = score.measures[0].events
    second_measure = score.measures[1].events

    expected_articulations = ["staccato", "accent", "trill-mark", "fermata"]
    assert first_measure[0].articulations == expected_articulations
    assert first_measure[0].ornaments == ["tremolo"]
    assert first_measure[1].is_chord
    assert first_measure[1].articulations == expected_articulations
    assert first_measure[1].ornaments == ["tremolo"]
    assert first_measure[2].kind == "rest"
    assert first_measure[2].articulations == []
    assert first_measure[2].ornaments == []
    assert first_measure[3].articulations == expected_articulations
    assert first_measure[3].ornaments == ["tremolo"]
    assert all(event.articulations == [] for event in second_measure)
    assert all(event.ornaments == [] for event in second_measure)


def test_measure_level_mark_can_follow_repeat_key_and_time_changes() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n|: 1=G 3/4 (^>) 1 2 3 :|")
    changed_measure = score.measures[1]

    assert changed_measure.repeat_start is True
    assert changed_measure.repeat_end is True
    assert changed_measure.target_key == "G"
    assert changed_measure.beats_per_measure == 3
    assert all(event.articulations == ["accent"] for event in changed_measure.events)


def test_measure_level_marks_dedupe_with_single_note_marks() -> None:
    score = parse_jianpu_score("1=C\n4/4\n(^l) (^>) ^l ^> 1 2 3 4 |")
    first_event = score.measures[0].events[0]

    assert first_event.articulations == ["accent"]
    assert first_event.ornaments == ["tremolo"]


def test_measure_level_mark_after_first_event_is_rejected() -> None:
    with pytest.raises(ValueError, match="小节级演奏标记"):
        parse_jianpu_score("1=C\n4/4\n1 (^l) 2 3 4 |")


def test_measure_level_time_signature_after_key_is_supported() -> None:
    # 合法的换调+换拍同行写法（也是写出器的输出格式），拍号紧跟调号后。
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n1=G 3/4 1 2 3 |")

    assert score.measures[1].target_key == "G"
    assert score.measures[1].beats_per_measure == 3
    assert score.measures[1].beat_type == 4


def test_ai_output_measure_labels_are_ignored() -> None:
    normalized = normalize_jianpu_text(
        "title=中阮\n1=C\n4/4\n272: 3' 3' 2' 2' | 1' 1' 7 7 |"
    )

    assert "272:" not in normalized
    assert "3' 3' 2' 2'" in normalized


def test_single_dotted_note_line_is_not_treated_as_measure_label() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1.   \n|")

    assert len(score.measures) == 1
    assert len(score.measures[0].events) == 1
    assert score.measures[0].events[0].pitches[0].degree == 1
    assert score.measures[0].events[0].duration == Fraction(3, 2)


@pytest.mark.parametrize(
    "body",
    [
        "^xy 1 2 3 4 |",
        "$^xy 1 2$ 3 4 5 |",
        "$^xy12$ 3 4 5 |",
    ],
)
def test_unknown_performance_marks_are_rejected(body: str) -> None:
    with pytest.raises(ValueError, match=r"不支持的演奏标记.*\^xy"):
        parse_jianpu_score(f"1=C\n4/4\n{body}")


def test_known_performance_marks_can_be_attached_to_notes() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 ^.2 ^>3 ^-4 |")
    events = score.measures[0].events

    assert [event.pitches[0].degree for event in events] == [1, 2, 3, 4]
    assert events[1].articulations == ["staccato"]
    assert events[2].articulations == ["accent"]
    assert events[3].articulations == ["tenuto"]


def test_compact_tuplet_supports_chords() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$[1+3]2$ 3 4 5 |")
    tuplet = score.measures[0].events[:2]

    assert tuplet[0].is_chord is True
    assert [pitch.degree for pitch in tuplet[0].pitches] == [3, 1]
    assert tuplet[1].pitches[0].degree == 2
    assert [event.tuplet_count for event in tuplet] == [2, 2]
