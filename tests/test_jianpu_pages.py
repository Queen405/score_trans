from fractions import Fraction

import pytest
from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    musicxml_to_jianpu,
    normalize_jianpu_text,
    parse_jianpu_score,
    parse_jianpu_scores,
)
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_text
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.models.score import Event, JianpuPitch, JianpuScore, Measure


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

    assert text.splitlines()[-1] == "[1+5] [2+6] |"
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
