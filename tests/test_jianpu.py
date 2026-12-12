from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

import pytest

from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    musicxml_file_to_jianpu,
    musicxml_to_jianpu,
    normalize_jianpu_text,
    parse_jianpu,
    parse_jianpu_score,
    parse_jianpu_scores,
)
from score_trans.domain.endings import normalize_ending_number
from score_trans.domain.jianpu_tokens import (
    duration_affixes,
    token_duration,
)
from score_trans.domain.musicxml import musicxml_to_score, score_to_jianpu_text
from score_trans.domain.parse.jianpu_text import (
    JianpuSyntaxError,
    parse_jianpu_parts,
    validate_jianpu_text,
)
from score_trans.domain.performance_marks import PERFORMANCE_MARKS
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.services.export.export_service import _pitch_to_midi
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure


def test_parse_simple_jianpu() -> None:
    options, tokens = parse_jianpu("1=G\n3/4\n1 2 3 | 0- |")

    assert options.key == "G"
    assert options.beats == 3
    assert [token.kind for token in tokens].count("bar") == 2
    assert tokens[0].value == "1"


def test_measure_level_key_and_time_signature_are_attached_to_following_measure() -> (
    None
):
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n1=G\n3/4\n1 2 3 |")

    assert score.measures[0].target_key == "C"
    assert score.measures[0].beats_per_measure == 4
    assert score.measures[1].target_key == "G"
    assert score.measures[1].beats_per_measure == 3
    assert score.measures[1].beat_type == 4


def _page_and_part_keys(text: str) -> list[tuple[str, list[str]]]:
    return [
        (part.score.target_key, [measure.target_key for measure in part.score.measures])
        for part in parse_jianpu_parts(text)
    ]


def test_page_without_key_inherits_latest_key_across_parts() -> None:
    text = (
        '// @page 1 name="a.png"\n// @part 1 name="A"\n'
        "1=G\n4/4\n1 2 3 4 |\n1=E 1 2 3 4 |\n"
        '// @part 2 name="B"\n4/4\n1 2 3 4 |\n'
        '// @page 2 name="b.png"\n// @part 1 name="A"\n1 2 3 4 |'
    )
    assert _page_and_part_keys(text) == [("G", ["G", "E"]), ("E", ["E"]), ("E", ["E"])]


def test_explicit_key_after_page_break_is_not_overwritten_by_inheritance() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=G\n1 2 3 4 |\n'
        '// @page 2\n// @part 1 name="A"\n1=C\n1 2 3 4 |'
    )
    assert _page_and_part_keys(text) == [("G", ["G"]), ("C", ["C"])]


def test_document_without_any_key_still_defaults_to_c() -> None:
    text = '// @page 1\n// @part 1 name="A"\n1 2 3 4 |'
    assert _page_and_part_keys(text) == [("C", ["C"])]


def test_inherited_key_roundtrip_is_explicit_and_stable() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=G\n4/4\n1 2 3 4 |\n'
        '1=E 1 2 3 4 |\n// @page 2\n// @part 1 name="A"\n1 2 3 4 |'
    )
    parts = parse_jianpu_parts(text)
    written = scores_to_jianpu_text([part.score for part in parts])
    assert '// @page 2\n// @part 1 name="A"\n1=E' in written
    assert _page_and_part_keys(written) == _page_and_part_keys(text)
    note = parts[-1].score.measures[0].events[0].pitches[0]
    assert _pitch_to_midi(note, parts[-1].score.target_key) == 64


def test_empty_following_part_does_not_reset_document_key() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=G\n1 2 3 4 |\n'
        '// @part 2 name="Empty"\n// @page 2\n// @part 1 name="A"\n1 2 3 4 |'
    )
    assert _page_and_part_keys(text)[-1] == ("G", ["G"])


def _page_and_part_meters(
    text: str,
) -> list[tuple[tuple[int, int], list[tuple[int, int]]]]:
    return [
        (
            (part.score.beats, part.score.beat_type),
            [
                (measure.beats_per_measure, measure.beat_type)
                for measure in part.score.measures
            ],
        )
        for part in parse_jianpu_parts(text)
    ]


def test_latest_meter_is_inherited_across_parts_and_pages() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n3/4\n1 2 3 |\n2/4 1 2 |\n'
        '// @part 2 name="B"\n1 2 |\n// @page 2\n// @part 1 name="A"\n1 2 |'
    )
    assert _page_and_part_meters(text) == [
        ((3, 4), [(3, 4), (2, 4)]),
        ((2, 4), [(2, 4)]),
        ((2, 4), [(2, 4)]),
    ]


def test_explicit_meter_after_page_break_overrides_inheritance() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n6/8\n1 2 3 |\n'
        '// @page 2\n// @part 1 name="A"\n4/4\n1 2 3 4 |'
    )
    assert _page_and_part_meters(text)[-1] == ((4, 4), [(4, 4)])


def test_key_and_meter_inherit_independently() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=G\n3/4\n1 2 3 |\n'
        "1=E 6/8 1 2 3 |\n"
        '// @page 2\n// @part 1 name="A"\n1=C\n1 2 3 |\n'
        '// @part 2 name="B"\n3/4\n1 2 3 |'
    )
    parts = parse_jianpu_parts(text)
    assert parts[1].score.target_key == "C"
    assert (parts[1].score.beats, parts[1].score.beat_type) == (6, 8)
    assert parts[2].score.target_key == "C"
    assert (parts[2].score.beats, parts[2].score.beat_type) == (3, 4)


def test_inherited_meter_roundtrip_preserves_measure_duration() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n3/4\n1 2 3 |\n2/4 1 2 |\n'
        '// @page 2\n// @part 1 name="A"\n1 2 |'
    )
    parts = parse_jianpu_parts(text)
    written = scores_to_jianpu_text([part.score for part in parts])
    assert '// @page 2\n// @part 1 name="A"\n1=G' not in written
    reparsed = parse_jianpu_parts(written)
    assert reparsed[-1].score.measures[0].duration == 2
    assert (reparsed[-1].score.beats, reparsed[-1].score.beat_type) == (2, 4)


@pytest.mark.parametrize(
    "change",
    [
        "tempo=80\n5 6 7 1 |",
        "tempo=80 5 6 7 1 |",
    ],
)
def test_measure_level_tempo_is_attached_to_following_measure(change: str) -> None:
    score = parse_jianpu_score(f"tempo=120\n1=C\n4/4\n1 2 3 4 |\n{change}\n1 2 3 4 |")

    assert score.tempo == 120
    assert [measure.tempo for measure in score.measures] == [120, 80, 80]


def test_measure_level_tempo_normalizes_to_a_standalone_line() -> None:
    normalized = normalize_jianpu_text(
        "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80 5 6 7 1 |"
    )

    assert "\ntempo=80\n5 6 7 1 |" in normalized
    assert [measure.tempo for measure in parse_jianpu_score(normalized).measures] == [
        120,
        80,
    ]


def test_missing_tempo_uses_120_without_rewriting_manual_text() -> None:
    source = "1=C\n4/4\n1 2 3 4 |\ntempo=120\n5 6 7 1 |"
    score = parse_jianpu_score(source)
    normalized = normalize_jianpu_text(source)

    assert score.tempo is None
    assert [measure.tempo for measure in score.measures] == [120, 120]
    assert "tempo=" not in normalized


def test_measure_level_tempo_after_notes_is_rejected() -> None:
    with pytest.raises(ValueError, match="速度.*必须写在该小节音符之前"):
        parse_jianpu_score("tempo=120\n1=C\n4/4\n1 2 tempo=80 3 4 |")


@pytest.mark.parametrize("value", ["0", "19", "301", "99999", "-5", "abc", "120.5"])
def test_tempo_must_be_an_integer_between_20_and_300(value: str) -> None:
    with pytest.raises(ValueError, match="tempo 必须是 20 到 300 之间的整数"):
        parse_jianpu_score(f"tempo={value}\n1=C\n4/4\n1 2 3 4 |")


@pytest.mark.parametrize("value", [20, 300])
def test_tempo_accepts_supported_boundaries(value: int) -> None:
    score = parse_jianpu_score(f"tempo={value}\n1=C\n4/4\n1 2 3 4 |")
    options, _tokens = parse_jianpu(f"tempo={value}\n1=C\n4/4\n1 2 3 4 |")

    assert score.tempo == value
    assert score.measures[0].tempo == value
    assert options.tempo == value


def test_leading_dotted_notes_are_not_stripped_as_measure_labels() -> None:
    note_score = parse_jianpu_score("1=C\n4/4\n1. q2 3 4 |")
    rest_score = parse_jianpu_score("1=C\n4/4\n0. 2 3 4 |")
    labelled_score = parse_jianpu_score("1=C\n4/4\n272: 1 2 3 4 |")

    assert [event.duration for event in note_score.measures[0].events] == [
        Fraction(3, 2),
        Fraction(1, 2),
        Fraction(1, 1),
        Fraction(1, 1),
    ]
    assert rest_score.measures[0].events[0].kind == "rest"
    assert rest_score.measures[0].events[0].duration == Fraction(3, 2)
    assert len(labelled_score.measures[0].events) == 4


def test_empty_measure_roundtrips_as_hidden_whole_rest() -> None:
    source = "1=C\n4/4\n1 2 3 4 |\n |\n5 6 7 1' |"

    score = parse_jianpu_score(source)

    assert len(score.measures) == 3
    assert len(score.measures[1].events) == 1
    assert score.measures[1].events[0].kind == "rest"
    assert score.measures[1].events[0].duration == Fraction(4, 1)
    assert score.measures[1].events[0].hidden is True
    assert score_to_jianpu_text(score).splitlines()[3] == "|"


def test_measure_rests_and_empty_bars_use_the_current_meter() -> None:
    score = parse_jianpu_score("1=C\n3/4\nw0 & 1 2 3 |\n5/8 |")
    first, second = score.measures
    assert first.events[0].measure_rest and not first.events[0].hidden
    assert first.events[0].duration == 3
    assert second.events[0].hidden and second.events[0].measure_rest
    assert second.events[0].duration == Fraction(5, 2)


@pytest.mark.parametrize(
    ("body", "blank_line"),
    [
        ("w0 || |: 1 2 3 4 :|", "|| |:"),
        ("|: 1 2 3 4 :| |: w0 |\n1 2 3 4 :|", "|"),
        ("|: 1 2 3 4 :|\n3/4 w0 |", "3/4 |"),
        ("|: 1 2 3 4 :|\n1=D w0 |", "1=D |"),
        ("|: 1 2 3 4 :|\ntempo=88\nw0 |", "|"),
    ],
)
def test_repeat_boundaries_preserve_hidden_bars_when_separated(
    body: str, blank_line: str
) -> None:
    score = parse_jianpu_score(f"1=C\n4/4\n{body}")
    blank_index = next(
        index
        for index, measure in enumerate(score.measures)
        if measure.events[0].measure_rest
    )
    score.measures[blank_index].events[0].hidden = True

    emitted = score_to_jianpu_text(score)
    assert blank_line in emitted.splitlines()
    assert "w0" not in emitted
    reparsed = parse_jianpu_score(emitted)
    assert len(reparsed.measures) == len(score.measures)
    assert reparsed.measures[blank_index].events[0].hidden
    for original, restored in zip(score.measures, reparsed.measures, strict=True):
        assert restored.duration == original.duration
        assert restored.repeat_start == original.repeat_start
        assert restored.repeat_end == original.repeat_end
        assert restored.section_end == original.section_end


def test_repeat_end_roundtrip_does_not_add_hidden_empty_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n|: 1 2 3 4 *2 :|")

    text = score_to_jianpu_text(score)
    reparsed = parse_jianpu_score(text)

    assert len(reparsed.measures) == 1
    assert reparsed.measures[0].repeat_end is True


def test_repeat_count_after_barline_applies_to_previous_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | *2")

    assert len(score.measures) == 1
    assert score.measures[0].repeat_count == 2


def test_repeat_count_after_repeat_end_applies_to_previous_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n|: 1 2 3 4 :| *2")

    assert len(score.measures) == 1
    assert score.measures[0].repeat_end is True
    assert score.measures[0].repeat_count == 2


def test_repeat_count_after_barline_does_not_spawn_hidden_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | *2 | 5 6 7 1 |")

    assert len(score.measures) == 2
    assert score.measures[0].repeat_count == 2
    assert score.measures[1].repeat_count == 1
    assert all(event.generated is False for event in score.measures[1].events)


def test_repeat_count_after_barline_does_not_leak_into_next_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | *2 |: 5 6 7 1 :|")

    assert len(score.measures) == 2
    assert score.measures[0].repeat_count == 2
    assert score.measures[1].repeat_start is True
    assert score.measures[1].repeat_count == 1


def test_repeat_count_after_barline_keeps_user_written_empty_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | *2 | | 5 6 7 1 |")

    assert len(score.measures) == 3
    assert score.measures[0].repeat_count == 2
    assert score.measures[1].events[0].kind == "rest"
    assert score.measures[1].events[0].hidden is True


def test_repeat_count_prefix_semantics_unchanged() -> None:
    trailing = parse_jianpu_score("1=C\n4/4\n1 2 3 4 *2 |")
    leading = parse_jianpu_score("1=C\n4/4\n*2 1 2 3 4 |")
    repeat_bracket = parse_jianpu_score("1=C\n4/4\n|: 1 2 3 4 *2 :|")
    after_repeat_start = parse_jianpu_score("1=C\n4/4\n|: *2 1 2 3 4 :|")

    assert trailing.measures[0].repeat_count == 2
    assert leading.measures[0].repeat_count == 2
    assert repeat_bracket.measures[0].repeat_count == 2
    assert repeat_bracket.measures[0].repeat_end is True
    assert after_repeat_start.measures[0].repeat_count == 2
    assert after_repeat_start.measures[0].repeat_start is True


def test_repeat_count_after_barline_roundtrips() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | *2")

    reparsed = parse_jianpu_score(score_to_jianpu_text(score))

    assert len(reparsed.measures) == 1
    assert reparsed.measures[0].repeat_count == 2


def test_ending_houses_parse_and_roundtrip() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1' h2' ||"
    )

    assert len(score.measures) == 3
    assert score.measures[0].repeat_start is True
    assert score.measures[1].ending_start == "1"
    assert score.measures[1].ending_stop == "1"
    assert score.measures[1].repeat_end is True
    assert score.measures[2].ending_start == "2"
    # || 自动闭合最后的房子
    assert score.measures[2].ending_stop == "2"

    reparsed = parse_jianpu_score(score_to_jianpu_text(score))

    assert [(m.ending_start, m.ending_stop) for m in reparsed.measures] == [
        (None, None),
        ("1", "1"),
        ("2", "2"),
    ]


def test_ending_house_spans_multiple_measures() -> None:
    score = parse_jianpu_score("{1.} 1 2 3 4 | 2 3 4 5 :|")

    assert score.measures[0].ending_start == "1"
    assert score.measures[0].ending_stop is None
    assert score.measures[1].ending_start is None
    assert score.measures[1].ending_stop == "1"


def test_ending_close_marker_stops_house_at_plain_barline() -> None:
    score = parse_jianpu_score("{1.} 1 2 3 4 | 2 3 4 5 | {.} 5 4 3 2 |")

    assert score.measures[0].ending_start == "1"
    assert score.measures[1].ending_stop == "1"
    assert score.measures[2].ending_start is None

    text = score_to_jianpu_text(score)
    assert "{.}" in text
    reparsed = parse_jianpu_score(text)
    assert reparsed.measures[1].ending_stop == "1"
    assert reparsed.measures[2].ending_start is None


def test_explicit_ending_close_is_written_at_page_end() -> None:
    score = parse_jianpu_score("|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1' 2' 1' |")

    text = score_to_jianpu_text(score)

    assert text.count("{.}") == 1
    assert text.splitlines()[-1].endswith("| {.}")


@pytest.mark.parametrize("barline", ["|", "||", ":|"])
def test_ending_discontinue_keeps_the_open_right_edge(barline: str) -> None:
    score = parse_jianpu_score(f"{{2.}} 1 2 3 4 {barline} {{~.}}")
    reparsed = parse_jianpu_score(score_to_jianpu_text(score))
    assert reparsed.measures[0].ending_stop is None
    assert reparsed.measures[0].ending_discontinue == "2"


@pytest.mark.parametrize("close", ["{.}", "{~.}"])
def test_explicit_page_end_keeps_next_pages_same_number_ending_separate(
    close: str,
) -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n'
        f"{{2.}} w1 |\nw2 | {close}\n"
        '// @page 2\n// @part 1 name="A"\n{2.} w3 |'
    )
    first, second = parse_jianpu_parts(text)
    last = first.score.measures[-1]
    assert (last.ending_stop, last.ending_discontinue) == (
        ("2", None) if close == "{.}" else (None, "2")
    )
    assert second.score.measures[0].ending_start == "2"


def test_unclosed_ending_continues_across_multiple_page_boundaries() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n{2.} w1 |\nw2 |\n'
        '// @page 2\n// @part 1 name="A"\n{2.} w3 |\nw4 |\n'
        '// @page 3\n// @part 1 name="A"\n{2.} w5 | {~.}'
    )
    first, second, third = parse_jianpu_parts(text)
    assert first.score.measures[0].ending_start == "2"
    assert second.score.measures[0].ending_start is None
    assert third.score.measures[0].ending_start is None
    assert third.score.measures[0].ending_discontinue == "2"


def test_ending_numbers_normalize_fullwidth_comma_and_spaces() -> None:
    score = parse_jianpu_score("{1， 2.} 1 2 3 4 |")

    assert score.measures[0].ending_start == "1,2"
    assert "{1,2.}" in score_to_jianpu_text(score)


def test_ending_auto_closes_at_score_end_without_barline() -> None:
    score = parse_jianpu_score("1=C\n4/4\n{1.} 1 2 3 4 | 2 3 4 5")

    assert score.measures[-1].ending_stop == "1"


def test_ending_marker_after_notes_is_an_error() -> None:
    with pytest.raises(JianpuSyntaxError, match="必须写在小节第一个音符之前"):
        parse_jianpu_score("1=C\n4/4\n1 2 {1.} 3 4 |")


def test_ending_duplicate_number_in_same_group_is_an_error() -> None:
    with pytest.raises(JianpuSyntaxError, match="同一反复组内重复"):
        parse_jianpu_score("{1.} 1 2 3 4 | {1.} 2 3 4 5 |")
    with pytest.raises(JianpuSyntaxError, match="同一反复组内重复"):
        parse_jianpu_score("{2.} 1 :| 2 | {2.} 3 |")


def test_ending_number_restarts_after_double_barline() -> None:
    score = parse_jianpu_score("{1.} 1 2 3 4 || {1.} 2 3 4 5 ||")

    assert [m.ending_start for m in score.measures] == ["1", "1"]


def test_ending_close_without_open_house_is_an_error() -> None:
    with pytest.raises(JianpuSyntaxError, match="没有开着的房子"):
        parse_jianpu_score("{.} 1 2 3 4 |")


def test_ending_malformed_brace_is_an_error() -> None:
    with pytest.raises(JianpuSyntaxError, match="房子标记格式无效"):
        parse_jianpu_score("{x.} 1 2 3 4 |")
    with pytest.raises(JianpuSyntaxError, match="房子标记格式无效"):
        parse_jianpu_score("{0.} 1 2 3 4 |")


def test_ending_empty_house_at_eof_is_an_error() -> None:
    with pytest.raises(JianpuSyntaxError, match="没有任何小节内容"):
        parse_jianpu_score("1=C\n4/4\n1 2 3 4 | {1.}")


def test_ending_house_survives_swallowed_empty_bar_after_repeat_end() -> None:
    # :| 之后的空小节被吞并；{2.} 挂到下一个真正产出的小节（复刻 |: 语义）。
    score = parse_jianpu_score("|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} | 7 1' 2' 1' |")

    assert len(score.measures) == 3
    assert score.measures[2].ending_start == "2"


def test_writer_does_not_put_rest_lyrics_in_note_lyric_stream() -> None:
    score = JianpuScore(
        measures=[
            Measure(
                source_number="1",
                duration=Fraction(4, 1),
                events=[
                    Event(kind="rest", duration=Fraction(1, 1), lyric="休"),
                    Event(
                        kind="note",
                        duration=Fraction(1, 1),
                        pitches=[JianpuPitch(1)],
                        lyric="唱",
                    ),
                ],
            )
        ]
    )

    text = score_to_jianpu_text(score)

    assert text.splitlines()[-1] == "/L: 唱/"


def test_writer_groups_events_by_voice_without_mutating_source_score() -> None:
    voice_two_first = Event(
        kind="note",
        duration=Fraction(1, 1),
        pitches=[JianpuPitch(5)],
        voice="2",
        start=Fraction(0, 1),
    )
    voice_one_first = Event(
        kind="note",
        duration=Fraction(1, 1),
        pitches=[JianpuPitch(1)],
        voice="1",
        start=Fraction(0, 1),
    )
    voice_two_second = Event(
        kind="note",
        duration=Fraction(1, 1),
        pitches=[JianpuPitch(6)],
        voice="2",
        start=Fraction(1, 1),
    )
    voice_one_second = Event(
        kind="note",
        duration=Fraction(1, 1),
        pitches=[JianpuPitch(2)],
        voice="1",
        start=Fraction(1, 1),
    )
    source_events = [
        voice_two_first,
        voice_one_first,
        voice_two_second,
        voice_one_second,
    ]
    score = JianpuScore(
        measures=[
            Measure(
                source_number="1",
                duration=Fraction(4, 1),
                events=source_events,
            )
        ]
    )

    text = score_to_jianpu_text(score, polyphony_mode="flatten")

    assert text.splitlines()[-1] == "1 2 5 6 |"
    assert score.measures[0].events == source_events


def test_measure_level_key_and_time_signature_roundtrip_to_text() -> None:
    normalized = normalize_jianpu_text("1=C\n4/4\n1 2 3 4 |\n1=G\n3/4\n1 2 3 |")

    assert "1=G" in normalized
    assert "3/4" in normalized
    assert "1 2 3 |" in normalized


def test_measure_level_key_and_time_signature_roundtrip_to_musicxml() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |\n1=G\n3/4\n1 2 3 |")

    assert xml.count("<key>") == 2
    assert "<fifths>1</fifths>" in xml
    assert xml.count("<time>") == 2
    assert "<beats>3</beats>" in xml


def test_key_or_time_signature_after_notes_is_rejected() -> None:
    # 拍号/调号必须写在该小节音符之前；写在音符后面会错误地切断当前小节。
    with pytest.raises(ValueError):
        parse_jianpu_score("1=C\n4/4\n1 2 3 4 3/4 1 2 3 |")
    with pytest.raises(ValueError, match="调号"):
        parse_jianpu_score("1=C\n4/4\n1 2 3 4 1=F 1 2 3 |")


def test_measure_level_signatures_roundtrip_without_empty_measures() -> None:
    # 写出器不应把调号/拍号当作空小节单独成行（曾经的 bug：1=F |  3/4 |）。
    normalized = normalize_jianpu_text("1=C\n4/4\n1 2 3 4 |\n1=G\n3/4\n1 2 3 |")

    assert "1=G 3/4 1 2 3 |" in normalized
    assert "1=G |" not in normalized
    assert "3/4 |" not in normalized


def test_jianpu_to_musicxml_contains_score() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |")

    assert "<score-partwise" in xml
    assert "<fifths>0</fifths>" in xml
    assert "<step>C</step>" in xml


def test_multi_part_marker_names_roundtrip_json_escaping() -> None:
    text = (
        '// @part 1 name="Violin \\"Solo\\" 🎻"\n'
        "1=C\n4/4\n1 2 3 4 |\n"
        '// @part 2 name="低音"\n'
        "1=C\n4/4\n5 6 7 1' |"
    )

    scores = parse_jianpu_scores(text)
    normalized = normalize_jianpu_text(text)

    assert [score.part_name for score in scores] == ['Violin "Solo" 🎻', "低音"]
    assert len(parse_jianpu_scores(normalized)) == 2
    assert 'name="Violin \\"Solo\\" 🎻"' in normalized


def test_measure_tempo_inherits_across_parts_and_pages() -> None:
    """tempo 与调号/拍号一样按文档顺序继承；显式声明覆盖继承值。"""
    text = (
        '// @page 1\n// @part 1 name="A"\n'
        "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |\n"
        '// @part 2 name="B"\n4/4\n1 2 3 4 |\n'
        '// @page 2\n// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="B"\n4/4\ntempo=100\n1 2 3 4 |\n'
        '// @page 3\n// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 |'
    )

    scores = parse_jianpu_scores(text)

    assert [measure.tempo for measure in scores[0].measures] == [120, 80]
    # 同页后续声部、下一页都继承上一个声部最后一小节的速度
    assert scores[1].measures[0].tempo == 80
    assert scores[2].measures[0].tempo == 80
    # 显式声明覆盖继承值，并继续向后传递
    assert scores[3].measures[0].tempo == 100
    assert scores[4].measures[0].tempo == 100


def test_w0_is_a_full_measure_rest_in_any_meter() -> None:
    for meter, expected in [
        ("4/4", Fraction(4)),
        ("3/4", Fraction(3)),
        ("6/8", Fraction(3)),
        ("3/8", Fraction(3, 2)),
        ("2/2", Fraction(4)),
    ]:
        text = f"1=C\n{meter}\nw0 |"
        score = parse_jianpu_score(text)
        event = score.measures[0].events[0]
        assert event.measure_rest is True
        assert event.duration == expected
        assert score.measures[0].validation_errors == []
        assert validate_jianpu_text(text, check_measure_durations=True) == []


def test_w0_can_fill_each_voice_lane() -> None:
    score = parse_jianpu_score("1=C\n3/4\nw0 & w0 |")
    events = score.measures[0].events
    assert [(event.voice, event.duration, event.measure_rest) for event in events] == [
        ("1", Fraction(3), True),
        ("2", Fraction(3), True),
    ]


@pytest.mark.parametrize("body", ["w0.", "w0-", "w0~", "~w0", "w0 1"])
def test_w0_rejects_duration_suffixes_ties_and_mixed_content(body: str) -> None:
    with pytest.raises(JianpuSyntaxError, match="全小节休止符"):
        parse_jianpu_score(f"1=C\n3/4\n{body} |")


def test_page_tail_key_meter_and_tempo_apply_to_next_page() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\ntempo=75\n1=G\n6/8\n1 2 3 |\n'
        "tempo=90\n4/4\n1=C\n"
        '// @page 2\n// @part 1 name="A"\n1 2 3 4 |'
    )

    first, second = parse_jianpu_scores(text)

    assert (first.target_key, first.beats, first.beat_type) == ("G", 6, 8)
    assert first.measures[0].tempo == 75
    assert (second.target_key, second.beats, second.beat_type) == ("C", 4, 4)
    assert (
        second.measures[0].target_key,
        second.measures[0].beats_per_measure,
        second.measures[0].beat_type,
        second.measures[0].tempo,
    ) == ("C", 4, 4, 90)


def test_multi_part_jianpu_to_musicxml_preserves_parts() -> None:
    text = (
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )

    xml = jianpu_to_musicxml(text, title="双声部")

    assert xml.count("<score-part id=") == 2
    assert xml.count("<part id=") == 2
    assert "<part-name>高音</part-name>" in xml
    assert "<part-name>低音</part-name>" in xml


def test_page_marker_with_parts_parses_without_error() -> None:
    text = (
        '// @page 1 name="page1.png"\n'
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )

    scores = parse_jianpu_scores(text)

    assert len(scores) == 2
    assert [s.part_name for s in scores] == ["高音", "低音"]
    assert all(s.page_count == 1 for s in scores)
    assert all(s.page_index == 0 for s in scores)
    assert all(s.page_input_file_name == "page1.png" for s in scores)


def test_page_marker_single_part_parses() -> None:
    text = '// @page 1 name="p.png"\n1=C\n4/4\n1 2 3 4 |'

    scores = parse_jianpu_scores(text)

    assert len(scores) == 1
    assert scores[0].page_input_file_name == "p.png"
    assert scores[0].page_index == 0
    assert scores[0].page_count == 1


def test_page_marker_roundtrip_preserves_info() -> None:
    text = (
        '// @page 1 name="page1.png"\n'
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )

    normalized = normalize_jianpu_text(text)

    assert '// @page 1 name="page1.png"' in normalized
    assert 'name="高音"' in normalized
    assert 'name="低音"' in normalized
    re_scores = parse_jianpu_scores(normalized)
    assert [s.part_name for s in re_scores] == ["高音", "低音"]
    assert all(s.page_input_file_name == "page1.png" for s in re_scores)


def test_page_marker_non_sequential_raises() -> None:
    text = "// @page 2\n1=C\n4/4\n1 2 3 4 |"

    with pytest.raises(ValueError, match="分页标记序号不连续"):
        parse_jianpu_scores(text)


def test_page_marker_with_bom_parses() -> None:
    text = '\ufeff// @page 1 name="p.png"\n// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |'

    scores = parse_jianpu_scores(text)

    assert len(scores) == 1
    assert scores[0].page_input_file_name == "p.png"
    assert scores[0].part_name == "高音"


def test_page_marker_before_part_with_real_score_text() -> None:
    text = (
        '// @page 1 name="微信图片_20260704184255_107_34.png"\n'
        '// @part 1 name="Piano(staff 1)"\n1=C\n4/4\nq0 |\n'
        '// @part 2 name="Piano(staff 2)"\n1=C\n4/4\nw0 |'
    )

    scores = parse_jianpu_scores(text)

    assert len(scores) == 2
    assert scores[0].page_input_file_name.startswith("微信图片")


def test_title_in_page_header_before_first_part_is_applied() -> None:
    text = (
        '// @page 1 name="p1.png"\n'
        "title=we are the world\n"
        '// @part 1 name="Piano"\n1=E\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="Piano"\n1=E\n4/4\n5 6 7 1 |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="Piano"\n1=E\n4/4\n2 3 4 5 |'
    )

    scores = parse_jianpu_scores(text)

    assert [score.title for score in scores] == ["we are the world"] * 3


def test_explicit_title_argument_overrides_page_header_title() -> None:
    text = (
        '// @page 1 name="p1.png"\n'
        "title=header\n"
        '// @part 1 name="Piano"\n1=E\n4/4\n1 2 3 4 |'
    )

    scores = parse_jianpu_scores(text, title="explicit")

    assert scores[0].title == "explicit"


def test_multi_page_part_numbering_resets_per_page() -> None:
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="高音"\n1=C\n4/4\n2 3 4 5 |\n'
        "// @part 2 name=\"低音\"\n1=C\n4/4\n6 7 1' 2' |"
    )

    scores = parse_jianpu_scores(text)

    assert len(scores) == 4
    assert [s.part_name for s in scores] == ["高音", "低音", "高音", "低音"]
    assert [s.page_index for s in scores] == [0, 0, 1, 1]
    assert [s.page_input_file_name for s in scores] == [
        "p1.png",
        "p1.png",
        "p2.png",
        "p2.png",
    ]


def test_part_numbering_non_sequential_within_page_raises() -> None:
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 3 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )

    with pytest.raises(
        ValueError, match="分谱标记序号不连续.*期望 @part 2.*实际 @part 3"
    ):
        parse_jianpu_scores(text)


def test_musicxml_to_jianpu_roundtrip_basic() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 | 0 q5 6. |")
    jianpu = musicxml_to_jianpu(xml)

    assert "1=C" in jianpu
    assert "4/4" in jianpu
    assert "1 2 3 4" in jianpu
    assert "0" in jianpu


def test_parse_duration_extension_suffix() -> None:
    _, tokens = parse_jianpu("0- 1--- |")

    assert tokens[0].duration == 2
    assert tokens[1].duration == 4


@pytest.mark.parametrize(
    "duration",
    [
        Fraction(1, 128),
        Fraction(1, 64),
        Fraction(1, 32),
        Fraction(1, 16),
        Fraction(1, 8),
        Fraction(3, 16),
        Fraction(7, 32),
        Fraction(15, 64),
        Fraction(1, 4),
        Fraction(1, 2),
        Fraction(7, 8),
        Fraction(1, 1),
        Fraction(7, 4),
        Fraction(9, 4),
        Fraction(5, 2),
        Fraction(7, 2),
        Fraction(5, 1),
    ],
)
def test_duration_affixes_roundtrip_every_supported_duration(
    duration: Fraction,
) -> None:
    prefix, suffix = duration_affixes(duration)

    assert token_duration(f"{prefix}5{suffix}") == duration


def test_duration_extensions_are_added_after_dots() -> None:
    assert token_duration("q5.-") == Fraction(7, 4)
    assert token_duration("q5..-") == Fraction(15, 8)


def test_parse_multiple_dots_uses_the_original_base_duration() -> None:
    score = parse_jianpu_score("1=C\n4/4\n5.. q6.. 7... |")
    events = score.measures[0].events

    assert [event.duration for event in events] == [
        Fraction(7, 4),
        Fraction(7, 8),
        Fraction(15, 8),
    ]
    assert [event.dotted for event in events] == [2, 2, 3]

    reparsed = parse_jianpu_score(score_to_jianpu_text(score))
    assert [event.duration for event in reparsed.measures[0].events] == [
        Fraction(7, 4),
        Fraction(7, 8),
        Fraction(15, 8),
    ]
    assert [event.dotted for event in reparsed.measures[0].events] == [2, 2, 3]


def test_duration_affixes_reject_unrepresentable_duration() -> None:
    with pytest.raises(ValueError, match="无法用简谱时值语法表示"):
        duration_affixes(Fraction(1, 6))


def test_exact_duration_roundtrips_without_rounding() -> None:
    source = "1=C\n4/4\n2/3$0$ 1/6$3$ 4/9$[1+3]$ |"
    restored = parse_jianpu_score(normalize_jianpu_text(source))
    assert [event.duration for event in restored.measures[0].events] == [
        Fraction(2, 3),
        Fraction(1, 6),
        Fraction(4, 9),
    ]
    assert [event.start for event in restored.measures[0].events] == [
        Fraction(0),
        Fraction(2, 3),
        Fraction(5, 6),
    ]
    assert not any(event.tuplet_spans for event in restored.measures[0].events)


@pytest.mark.parametrize("token", ["@2/3:1", "2/3$@1/2:3$", "0/3$1$", "1/0$1$"])
def test_exact_duration_rejects_old_and_invalid_events(token: str) -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score(f"1=C\n4/4\n{token} |")


@pytest.mark.parametrize(
    "word", ["@1/3:0", "@1/3:{la}", "1/0$0$", "0/3${la}$", "1/3$la$"]
)
def test_fractional_lyrics_reject_old_and_invalid_words(word: str) -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score(f"1=C\n4/4\n1 2 3 4 |\n/L: {word} 春/")


def test_lyric_dollar_signs_survive_normalization() -> None:
    source = "1=C\n4/4\n1 1/3$2$ |\n/L: cost$ 1/3${sale$}$/"
    score = parse_jianpu_score(normalize_jianpu_text(source))
    lyrics = score.measures[0].text_blocks
    assert [(lyric.text, lyric.duration) for lyric in lyrics] == [
        ("cost$", Fraction(1)),
        ("sale$", Fraction(1, 3)),
    ]


def test_parse_repeated_d_duration_prefixes() -> None:
    _, tokens = parse_jianpu("dd1 ddd2 dddd3 ddddd4 |")

    assert [token.duration for token in tokens[:4]] == [
        Fraction(1, 16),
        Fraction(1, 32),
        Fraction(1, 64),
        Fraction(1, 128),
    ]


def test_parse_explicit_accidental_tokens() -> None:
    _, tokens = parse_jianpu("n7 bb6 x4 #5 b3 |")

    assert [token.accidental for token in tokens[:5]] == [0, -2, 2, 1, -1]
    assert [token.value for token in tokens[:5]] == ["7", "6", "4", "5", "3"]


def test_natural_token_cancels_active_key_signature_in_domain_pitch() -> None:
    score = parse_jianpu_score("1=G\n4/4\nn7 7 1 2 |")
    natural = score.measures[0].events[0].pitches[0]
    key_signature_note = score.measures[0].events[1].pitches[0]

    assert natural.accidental == -1
    assert natural.accidental_text == "n"
    assert key_signature_note.accidental == 0
    assert "n7 7" in score_to_jianpu_text(score)


@pytest.mark.parametrize("dynamic", ["pppp", "ffff", "sf", "fz", "rfz", "sfp"])
def test_extended_musicxml_dynamics_are_valid_jianpu_tokens(dynamic: str) -> None:
    score = parse_jianpu_score(f"1=C\n4/4\n\\{dynamic} 1 2 3 4 |")

    assert score.measures[0].events[0].dynamic == dynamic


def test_line_start_sharp_note_is_not_treated_as_comment() -> None:
    score = parse_jianpu_score("1=C\n4/4\n#5 6 7 1' |\n2 3 4 5 |")

    assert len(score.measures) == 2
    first_event = score.measures[0].events[0]
    assert first_event.source_token == "#5"
    assert first_event.pitches[0].degree == 5
    assert first_event.pitches[0].accidental == 1


def test_double_slash_comments_are_ignored() -> None:
    text = (
        "// whole line comment\n"
        "1=C // key comment\n"
        "4/4 // time comment\n"
        "#5 6 7 1' | // measure comment\n"
        "// another comment\n"
        "2 3 4 5 |"
    )
    normalized = normalize_jianpu_text(text)

    # 注释行被剥离；唯一的 `//` 来自分谱标记（单声部也输出 @part）
    assert normalized.count("//") == 1
    assert normalized.startswith('// @part 1 name=""')
    assert "#5 6 7 1' |" in normalized
    assert "2 3 4 5 |" in normalized


def test_normalize_jianpu_text_can_force_accidental_mode() -> None:
    text = "1=C\n4/4\nb7 #4 1 2 |"

    assert "#6 #4 1 2 |" in normalize_jianpu_text(
        text,
        accidental_mode="sharp",
    )
    assert "b7 b5 1 2 |" in normalize_jianpu_text(
        text,
        accidental_mode="flat",
    )


def test_musicxml_file_to_jianpu_reads_mxl(tmp_path) -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 |")
    mxl = tmp_path / "score.mxl"
    with ZipFile(mxl, "w") as archive:
        archive.writestr("score.xml", xml)
        archive.writestr("META-INF/container.xml", "<container/>")

    assert "1 2" in musicxml_file_to_jianpu(mxl)


def test_parse_new_project_syntax_chords_lyrics_and_marks() -> None:
    score = parse_jianpu_score(
        "title=瑞雪迎春\n1=D\n4/4\nq1 #2. ^r [1+3+5] \\f 4~ | ~4 (5 6) |\n/L: 春 风 又 绿/"
    )

    assert score.title == "瑞雪迎春"
    assert score.target_key == "D"
    assert score.measures[0].events[0].duration == Fraction(1, 2)
    assert score.measures[0].events[1].pitches[0].accidental == 1
    assert score.measures[0].events[2].is_chord
    assert score.measures[0].events[2].articulations == ["trill-mark"]
    assert score.measures[0].events[3].dynamic == "f"
    assert score.measures[0].events[3].tie_start is True
    assert score.measures[1].events[0].tie_stop is True
    assert score.measures[0].events[0].lyric == "春"


def test_timed_lyrics_align_by_duration_and_keep_verse_tracks() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n1 2 3 4 | 5 6 7 1' |\n/L: 春 q眠 q不 & 星 s闪 s亮 | q0 q觉 & 光/"
    )

    first_measure_lyrics = [
        (block.text, block.start, block.duration, block.lyric_verse)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ]
    assert first_measure_lyrics == [
        ("春", Fraction(0), Fraction(1), 1),
        ("眠", Fraction(1), Fraction(1, 2), 1),
        ("不", Fraction(3, 2), Fraction(1, 2), 1),
        ("星", Fraction(0), Fraction(1), 2),
        ("闪", Fraction(1), Fraction(1, 4), 2),
        ("亮", Fraction(5, 4), Fraction(1, 4), 2),
    ]
    second_measure_lyrics = [
        block.text
        for block in score.measures[1].text_blocks
        if block.role == "lyric" and block.lyric_verse == 1
    ]
    assert second_measure_lyrics == ["觉"]
    assert "&" in score_to_jianpu_text(score)


def test_timed_lyric_literal_hyphen_and_period_are_preserved() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: q一- q二./")

    assert [
        (block.text, block.start, block.duration)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ] == [
        ("一-", Fraction(0), Fraction(1, 2)),
        ("二.", Fraction(1, 2), Fraction(1, 2)),
    ]


def test_lyric_words_starting_with_duration_letters_are_preserved() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: so he we star/")

    blocks = [
        (block.text, block.duration)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ]
    assert blocks == [
        ("so", Fraction(1)),
        ("he", Fraction(1)),
        ("we", Fraction(1)),
        ("star", Fraction(1)),
    ]


def test_brace_syntax_parses_english_lyrics_with_duration() -> None:
    """h{Twinkle}、q{star} 等花括号语法为英文歌词指定时值。"""
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: h{Twinkle} q{star} s{hello}/")

    assert [
        (block.text, block.start, block.duration)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ] == [
        ("Twinkle", Fraction(0), Fraction(2)),
        ("star", Fraction(2), Fraction(1, 2)),
        ("hello", Fraction(5, 2), Fraction(1, 4)),
    ]


def test_brace_syntax_preserves_punctuation_in_content() -> None:
    """花括号内的标点属于歌词正文，不影响时值解析。"""
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: h{Twinkle.} q{star-}/")

    assert [
        (block.text, block.duration)
        for block in score.measures[0].text_blocks
        if block.role == "lyric"
    ] == [
        ("Twinkle.", Fraction(2)),
        ("star-", Fraction(1, 2)),
    ]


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
    events = musicxml_to_score(jianpu_to_musicxml(normalized)).measures[0].events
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


def test_ruan_marks_parse_and_legacy_profile_normalizes() -> None:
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

    legacy = parse_jianpu_score("instrument=zhongruan\n1=C\n4/4\n^l 1 2 3 4 |")
    assert legacy.instrument_profile == "ruan"
    assert "instrument=ruan" in score_to_jianpu_text(legacy)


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
