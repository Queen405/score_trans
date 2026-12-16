from fractions import Fraction
from zipfile import ZipFile

import pytest
from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    musicxml_to_jianpu,
    normalize_jianpu_text,
    parse_jianpu,
    parse_jianpu_score,
)
from score_trans.domain.notation.jianpu_tokens import (
    duration_affixes,
    token_duration,
)
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.write.jianpu_text import score_to_jianpu_text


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

    from score_trans.services.files.musicxml import read_musicxml_text

    assert "1 2" in musicxml_to_jianpu(read_musicxml_text(mxl))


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
