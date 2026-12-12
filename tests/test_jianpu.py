from fractions import Fraction

import pytest
from score_trans.domain.jianpu import (
    normalize_jianpu_text,
    parse_jianpu,
    parse_jianpu_score,
)
from score_trans.domain.musicxml import score_to_jianpu_text
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text
from score_trans.services.export.export_service import _pitch_to_midi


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
