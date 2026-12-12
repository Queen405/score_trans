from fractions import Fraction

import pytest
from score_trans.domain.jianpu import (
    parse_jianpu_score,
)
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import score_to_jianpu_text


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
