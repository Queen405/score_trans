from fractions import Fraction
from pathlib import Path

import pytest
from score_trans.domain.endings import normalize_ending_number
from score_trans.domain.jianpu import (
    parse_jianpu_score,
    parse_jianpu_scores,
)
from score_trans.domain.mark_catalog import PERFORMANCE_MARKS
from score_trans.domain.parse.diagnostics import validate_jianpu_text
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure


def test_continuous_slide_marks_previous_and_target_notes() -> None:
    score = parse_jianpu_score("instrument=erhu\n1=C\n4/4\n1 2 3 4 |\n^lh 5 6 7 1 |")
    start = score.measures[0].events[-1]
    stop = score.measures[1].events[0]

    assert start.slide_start is True
    assert stop.slide_stop is True
    assert "^lh 5" in score_to_jianpu_text(score)


def test_continuous_slide_requires_a_previous_note() -> None:
    with pytest.raises(ValueError, match="没有可连接的起始音"):
        parse_jianpu_score("instrument=erhu\n1=C\n4/4\n^lh 1 2 3 4 |")


def test_guzheng_marks_parse_with_reused_canonical_ids() -> None:
    score = parse_jianpu_score(
        "instrument=guzheng\n1=C\n4/4\n"
        "^l ^sy ^sx ^zr ^bq ^zb ^sg ^xg ^cy ^sh ^xh ^zs ^zx 1 |\n"
        "^st [3+5] ^sm [1+2] ^py [1+3+5] 2 |"
    )
    first = score.measures[0].events[0]
    chord_events = score.measures[1].events[:3]

    assert score.instrument_profile == "guzheng"
    assert first.ornaments == ["tremolo"]
    assert {
        "guzheng-sweep-tremolo",
        "string-sweep",
        "natural-harmonic",
        "guzheng-board-front-flower",
        "guzheng-on-beat-flower",
        "guzheng-ascending-scrape",
        "guzheng-descending-scrape",
        "guzheng-vibrato",
        "scoop",
        "plop",
        "guzheng-ornament-up-slide",
        "guzheng-ornament-down-slide",
    } == set(first.technical)
    assert chord_events[0].technical == ["guzheng-double-tuo"]
    assert chord_events[1].technical == ["guzheng-double-mo"]
    assert chord_events[2].technical == ["arpeggio"]


def test_ruan_marks_parse_with_the_canonical_profile() -> None:
    score = parse_jianpu_score(
        "instrument=ruan\n1=C\n4/4\n^l ^sx ^zr ^q{2} 1 2 3 4 |\n3 ^lh 5 ^py [1+3+5] 2 |"
    )
    first = score.measures[0].events[0]

    assert score.instrument_profile == "ruan"
    assert first.ornaments == ["tremolo"]
    assert [pitch.degree for pitch in first.grace_before] == [2]
    assert first.technical == ["string-sweep", "natural-harmonic"]
    assert score.measures[1].events[0].slide_start is True
    assert score.measures[1].events[1].slide_stop is True
    assert score.measures[1].events[2].technical == ["arpeggio"]


def test_instrument_profile_rejects_retired_alias() -> None:
    with pytest.raises(ValueError, match="不支持的乐器模式"):
        parse_jianpu_score("instrument=zhongruan\n1=C\n4/4\n1 2 3 4 |")


def test_ruan_arpeggio_requires_a_chord() -> None:
    with pytest.raises(ValueError, match="必须跟随和弦"):
        parse_jianpu_score("instrument=ruan\n1=C\n4/4\n^py 1 2 3 4 |")


@pytest.mark.parametrize("token", ["st", "sm", "py"])
def test_guzheng_chord_only_marks_reject_single_notes(token: str) -> None:
    with pytest.raises(ValueError, match="必须跟随和弦"):
        parse_jianpu_score(f"instrument=guzheng\n1=C\n4/4\n^{token} 1 2 3 4 |")


def test_guzheng_continuous_slide_infers_direction() -> None:
    score = parse_jianpu_score("instrument=guzheng\n1=C\n4/4\n3 ^lh 5 5 ^lh 3 |")
    events = score.measures[0].events

    assert [event.slide_direction for event in events] == [
        "up",
        "up",
        "down",
        "down",
    ]


def test_guzheng_continuous_slide_rejects_ambiguous_endpoints() -> None:
    with pytest.raises(ValueError, match="起止音高不能相同"):
        parse_jianpu_score("instrument=guzheng\n1=C\n4/4\n3 ^lh 3 2 1 |")
    with pytest.raises(ValueError, match="只能连接两个单音"):
        parse_jianpu_score("instrument=guzheng\n1=C\n4/4\n[1+3] ^lh 5 2 1 |")


def test_guzheng_flower_marks_preserve_written_note_duration() -> None:
    score = parse_jianpu_score("instrument=guzheng\n1=C\n4/4\n^bq q3 ^zb h4 q1 2 |")
    events = score.measures[0].events

    assert events[0].duration == Fraction(1, 2)
    assert events[1].duration == Fraction(2, 1)


def test_performance_mark_tokens_are_unique_and_new_tokens_are_short() -> None:
    tokens = [mark.token for mark in PERFORMANCE_MARKS]
    guzheng_tokens = {
        "sy",
        "sx",
        "st",
        "sm",
        "py",
        "bq",
        "zb",
        "sg",
        "xg",
        "cy",
        "zs",
        "zx",
    }

    assert len(tokens) == len(set(tokens))
    assert guzheng_tokens <= set(tokens)
    assert all(token.isalpha() and 1 <= len(token) <= 2 for token in guzheng_tokens)


def test_standard_musicxml_marks_have_jianpu_tokens() -> None:
    score = parse_jianpu_score("1=C\n4/4\n^! 1 ^t 2 ^t' 3 4 |")
    events = score.measures[0].events

    assert events[0].articulations == ["staccatissimo"]
    assert events[1].ornaments == ["turn"]
    assert events[2].ornaments == ["inverted-turn"]
    assert "^! 1 ^t 2 ^t' 3" in score_to_jianpu_text(score)


def test_event_token_with_stuck_dynamic_and_duration_prefix_parses() -> None:
    score = parse_jianpu_score("1=C\n4/4\n\\pph[3'+4+4] h0 |")
    event = score.measures[0].events[0]

    assert event.dynamic == "pp"
    assert event.duration == Fraction(2)
    assert [pitch.degree for pitch in event.pitches] == [3, 4, 4]


def test_event_token_with_slur_and_stuck_dynamic_parses() -> None:
    score = parse_jianpu_score("1=C\n4/4\n(\\pp6 7 1' 2') |")
    event = score.measures[0].events[0]

    assert event.dynamic == "pp"
    assert event.slur_start is True
    assert event.pitches[0].degree == 6


def test_event_token_with_stuck_articulation_and_duration_parses() -> None:
    score = parse_jianpu_score("1=C\n4/4\n^>q1 2 3 4 |")
    event = score.measures[0].events[0]

    assert event.articulations == ["accent"]
    assert event.duration == Fraction(1, 2)


def test_event_token_with_multiple_stuck_prefixes_parses() -> None:
    score = parse_jianpu_score("1=C\n4/4\n\\pp^>q1 2 3 4 |")
    event = score.measures[0].events[0]

    assert event.dynamic == "pp"
    assert event.articulations == ["accent"]
    assert event.duration == Fraction(1, 2)


def test_validate_accepts_stuck_dynamic_prefix_token() -> None:
    diagnostics = validate_jianpu_text("1=C\n4/4\n\\pph[3'+4+4] h0 |")

    assert not diagnostics


@pytest.mark.parametrize(
    "duration, token", [(Fraction(1), "4"), (Fraction(1, 3), "1/3$4$")]
)
def test_single_note_tuplet_group_writes_without_a_ratio(
    duration: Fraction, token: str
) -> None:
    event = Event(
        kind="note",
        duration=duration,
        pitches=[JianpuPitch(4)],
        tuplet_start=True,
        tuplet_stop=True,
        tuplet_count=3,
        tuplet_normal_count=2,
    )
    score = JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(4),
                events=[
                    event,
                    Event(kind="note", duration=4 - duration, pitches=[JianpuPitch(5)]),
                ],
            )
        ]
    )

    text = score_to_jianpu_text(score)

    assert text.splitlines()[-1].split()[0] == token
    restored = parse_jianpu_score(text).measures[0].events[0]
    assert restored.duration == duration
    assert not restored.tuplet_spans


def test_stuck_dynamic_takes_precedence_over_pending_dynamic() -> None:
    score = parse_jianpu_score("1=C\n4/4\n\\f \\pp6 7 1' 2' |")
    events = score.measures[0].events

    assert events[0].dynamic == "pp"
    assert events[1].dynamic == "f"


def test_pending_dynamic_still_consumed_by_plain_note() -> None:
    score = parse_jianpu_score("1=C\n4/4\n\\pp q1 2 3 4 |")

    assert score.measures[0].events[0].dynamic == "pp"


def test_playback_alignment_fixture_note_count() -> None:
    """Pin the MIDI note count the frontend highlight indexes against.

    The editor highlights by `span.index == currentNoteIndex`, where the index is
    a MIDI note ordinal. desktop/scripts/test-jianpu-playback-spans.mjs asserts
    the same fixture yields the same count on the frontend side; if these two
    numbers ever disagree, the highlight drifts by the difference.
    """
    text = (Path(__file__).parent / "fixtures" / "playback_alignment.jianpu").read_text(
        encoding="utf-8"
    )

    notes = [
        event
        for score in parse_jianpu_scores(text)
        for measure in score.measures
        for event in measure.events
        if event.kind != "rest" and event.pitches
    ]

    assert len(notes) == 180


@pytest.mark.parametrize("raw", ["1foo2.", "abc1.", "1..2", "1,-2", "1;2", "0"])
def test_ending_number_rejects_non_numeric_affixes(raw: str) -> None:
    with pytest.raises(ValueError, match="房子编号无效"):
        normalize_ending_number(raw)


def test_double_barline_section_end_survives_text_roundtrip() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 || {1.} 5 6 5 4 |")

    assert score.measures[0].section_end is True
    text = score_to_jianpu_text(score)
    assert "||" in text
    reparsed = parse_jianpu_score(text)
    assert reparsed.measures[0].section_end is True
