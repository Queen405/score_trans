from fractions import Fraction

import pytest
from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    normalize_jianpu_text,
    parse_jianpu_score,
)
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure


def test_writer_keeps_accidental_tuplet_members_space_delimited() -> None:
    score = parse_jianpu_score("1=F\n4/4\n$4' 3' b2'$ |")

    text = score_to_jianpu_text(score)
    reparsed = parse_jianpu_score(text)

    assert "$4' 3' b2'$" in text
    assert [
        (event.pitches[0].degree, event.pitches[0].accidental)
        for event in reparsed.measures[0].events
    ] == [(4, 0), (3, 0), (2, -1)]


def test_underfilled_measure_records_validation_error() -> None:
    measure = parse_jianpu_score("1=C\n4/4\n1 2 |").measures[0]

    assert measure.validation_errors == ["小节少拍：实际 2，目标 4"]


def test_second_key_declaration_before_notes_is_measure_level_change() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1=G\n1 2 3 4 |")

    assert score.target_key == "C"
    assert score.measures[0].target_key == "G"


def test_postfix_double_accidentals_are_supported() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1bb 2x 3 4 |")
    pitches = [event.pitches[0] for event in score.measures[0].events]

    assert [pitch.accidental for pitch in pitches] == [-2, 2, 0, 0]
    assert "bb1 x2 3 4 |" in score_to_jianpu_text(score)


def test_chord_duration_prefix_before_brackets_is_supported() -> None:
    normalized = normalize_jianpu_text(
        "1=C\n4/4\nq[1+3+5] q[1+3+5] q[1+3+5] q[1+3+5] |"
    )

    assert "q[" in normalized
    assert "[q1" not in normalized


def test_tuplet_group_total_duration_is_one_beat() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$123$ 4 5 6 |")
    events = score.measures[0].events

    assert [event.duration for event in events[:3]] == [Fraction(1, 3)] * 3
    assert sum((event.duration for event in events[:3]), Fraction(0, 1)) == Fraction(
        1, 1
    )
    assert events[0].tuplet_start is True
    assert events[2].tuplet_stop is True
    assert events[0].tuplet_count == 3


@pytest.mark.parametrize(
    ("group", "durations"),
    [
        ("q$123$", [Fraction(1, 6)] * 3),
        ("h$123$", [Fraction(2, 3)] * 3),
        ("$q1 s2$", [Fraction(2, 3), Fraction(1, 3)]),
        ("q$q1 s2$", [Fraction(1, 3), Fraction(1, 6)]),
        ("2/3$q1. s2$", [Fraction(1, 2), Fraction(1, 6)]),
        ("1/3$s1 s2$", [Fraction(1, 6)] * 2),
        (
            "43/54$1-------- 2----------------- 3---------------$",
            [Fraction(1, 6), Fraction(1, 3), Fraction(8, 27)],
        ),
        ("q$1 0 [2+3]$", [Fraction(1, 6)] * 3),
    ],
)
def test_tuplet_group_length_is_distributed_by_written_weights(
    group: str, durations: list[Fraction]
) -> None:
    text = "1=C\n4/4\n" + group + " 4 |"
    events = parse_jianpu_score(normalize_jianpu_text(text)).measures[0].events
    assert [event.duration for event in events] == [*durations, Fraction(1)]
    assert events[-1].start == sum(durations)


@pytest.mark.parametrize(
    "group",
    [
        "$3:2;s1 s2$",
        "0/3$12$",
        "1/0$12$",
        "q$$",
        "q$123456;6:4$",
        "1/3$1;1:2$",
        "$12$@3:2",
    ],
)
def test_invalid_tuplet_is_rejected(group: str) -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score(group + " |")


def test_six_equal_tuplet_notes_infer_ratio_without_a_tag() -> None:
    normalized = normalize_jianpu_text("1=C\n4/4\n(q$123456$) |")
    assert "(q$123456$)" in normalized
    events = musicxml_to_scores(jianpu_to_musicxml(normalized))[0].measures[0].events
    assert [
        (event.duration, event.tuplet_count, event.tuplet_normal_count)
        for event in events
    ] == [(Fraction(1, 12), 6, 4)] * 6
    assert events[0].slur_start and events[-1].slur_stop


def test_tuplet_group_normalizes_back_to_dollar_syntax() -> None:
    normalized = normalize_jianpu_text("1=C\n4/4\n$1234$ 1 2 3 |")

    assert "$1234$" in normalized


def test_tuplet_group_accepts_note_marks_inside_dollar_syntax() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$^.1 ^>2 ^-3$ 4 5 6 |")
    events = score.measures[0].events[:3]

    assert [event.duration for event in events] == [Fraction(1, 3)] * 3
    assert [event.articulations for event in events] == [
        ["staccato"],
        ["accent"],
        ["tenuto"],
    ]
    assert events[0].tuplet_start is True
    assert events[2].tuplet_stop is True


def test_tuplet_group_writes_note_marks_inside_dollar_syntax() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$^.1 ^>2 ^-3$ 4 5 6 |")
    text = score_to_jianpu_text(score)

    assert "$^.1 ^>2 ^-3$" in text


@pytest.mark.parametrize("prefix", ["", r"\f "])
def test_tuplet_tremolo_before_half_weight_round_trips(prefix: str) -> None:
    text = f"instrument=ruan\n1=C\n4/4\nh$^l [4+2] {prefix}^l h[4+2]$ 1 2 |"
    written = score_to_jianpu_text(parse_jianpu_score(text))
    assert f"{prefix}^l h[4+2]" in written
    events = parse_jianpu_score(written).measures[0].events[:2]
    assert [event.duration for event in events] == [Fraction(2, 3), Fraction(4, 3)]
    assert all(event.ornaments == ["tremolo"] for event in events)
    assert not any(event.slide_start or event.slide_stop for event in events)
    assert events[1].dynamic == ("f" if prefix else None)


def test_tuplet_continuous_slide_is_preserved() -> None:
    text = "instrument=ruan\n1=C\n4/4\nh$1 ^lh2 3$ 1 2 |"
    written = score_to_jianpu_text(parse_jianpu_score(text))
    assert "^lh2" in written
    events = parse_jianpu_score(written).measures[0].events
    assert events[0].slide_start and events[1].slide_stop
    assert "tremolo" not in events[1].ornaments


def test_ai_dotted_duration_prefix_variant_is_rejected() -> None:
    try:
        parse_jianpu_score("1=C\n4/4\nh.4' |")
    except ValueError as exc:
        assert "附点" in str(exc)
        assert "h4'." in str(exc)
    else:
        raise AssertionError("prefix-before-degree dotted `h.4'` should be rejected")


def test_score_to_jianpu_text_preserves_marks_and_lyrics() -> None:
    score = parse_jianpu_score(
        "title=完整\n1=C\n4/4\n|: \\mf ^> (q1~ ~q1) q[1+3+5] q0 :|\n/L: 春 风/"
    )
    text = score_to_jianpu_text(score)

    assert "|:" in text
    assert ":|" in text
    assert "\\mf" in text
    assert "^>" in text
    assert "(q1~" in text
    assert "~q1)" in text
    assert "q[5+3+1]" in text
    assert "/L: 春 风/" in text


def test_score_to_jianpu_text_only_writes_supported_mark_tokens() -> None:
    score = JianpuScore(target_key="C", source_key="C", beats=4, beat_type=4)
    score.measures.append(
        Measure(
            source_number="1",
            duration=Fraction(4, 1),
            events=[
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(1)],
                    articulations=["breath-mark", "accent"],
                ),
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(2)],
                    ornaments=["tremolo", "turn"],
                ),
                Event(kind="rest", duration=Fraction(2, 1)),
            ],
        )
    )

    text = score_to_jianpu_text(score)

    assert "^breath-mark" not in text
    assert "^turn" not in text
    assert "^> 1" in text
    assert "^l ^t 2" in text
    parse_jianpu_score(text)


def test_hidden_rest_is_omitted_from_jianpu_text() -> None:
    """删除产生的休止符（hidden=True）不输出 0，简谱里那一拍消失。"""
    score = JianpuScore(target_key="C", source_key="C", beats=4, beat_type=4)
    score.measures.append(
        Measure(
            source_number="1",
            duration=Fraction(4, 1),
            events=[
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(1)],
                ),
                Event(kind="rest", duration=Fraction(1, 1), hidden=True),
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(3)],
                ),
                Event(
                    kind="note",
                    duration=Fraction(1, 1),
                    pitches=[JianpuPitch(4)],
                ),
            ],
        )
    )

    text = score_to_jianpu_text(score)

    assert "1 3 4" in text
    assert "0" not in text


def test_erhu_profile_marks_parse_normalize_and_dedupe() -> None:
    text = (
        "instrument=erhu\n1=C\n4/4\n"
        "^lg ^tg ^pg ^1 ^zr ^rg ^bx ^sh ^xh ^dh ^ds ^dx "
        "^hx ^hs ^sc ^xc ^kx ^nx ^wx ^jx ^gx ^lg 1 2 3 4 |"
    )

    score = parse_jianpu_score(text)
    event = score.measures[0].events[0]
    normalized = normalize_jianpu_text(text)

    assert score.instrument_profile == "erhu"
    assert event.technical.count("down-bow") == 1
    assert set(event.technical) == {
        "down-bow",
        "up-bow",
        "throw-bow",
        "fingering-1",
        "natural-harmonic",
        "artificial-harmonic",
        "pluck",
        "scoop",
        "plop",
        "finger-pad-slide",
        "doit",
        "falloff",
        "lower-return-slide",
        "upper-return-slide",
        "open-string",
        "inner-string",
        "outer-string",
        "hook-string",
    }
    assert event.ornaments == ["upper-trill", "lower-trill"]
    assert event.articulations == ["breath-mark"]
    assert normalized.count("^lg") == 1
    assert "instrument=erhu" in normalized
