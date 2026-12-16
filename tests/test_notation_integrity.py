from __future__ import annotations

from fractions import Fraction
import xml.etree.ElementTree as ET
import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_scores
from score_trans.domain.parse.preview.live_jianpu import select_live_measure
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.domain.playback.playback_timeline import score_parts
from score_trans.models.export.schemas import ExportMidiTextRequest
from score_trans.services.export.notation import prepare_playback
from score_trans.services.render.main import render_scores_a4_pages


def test_second_voice_keeps_parallel_ranges() -> None:
    src = r"1 2 3 4 & \8+ \< 5 6 \8! 7 1 \! |"
    doc = scores_to_jianpu_document(parse_jianpu_scores(src), polyphony_mode="preserve")
    a, b = parse_jianpu_scores(doc.text)
    assert not a.measures[0].ranges
    assert len(b.measures[0].ranges) == 2
    assert [e.pitches[0].octave for e in b.measures[0].events] == [1, 1, 0, 0]


def test_end_of_measure_opening_does_not_shift_pitch() -> None:
    src = r"1 2 3 4 \8+ | 5 6 \8! 7 1 |"
    doc = scores_to_jianpu_document(parse_jianpu_scores(src), polyphony_mode="preserve")
    score = parse_jianpu_scores(doc.text)[0]
    assert [e.pitches[0].octave for m in score.measures for e in m.events] == [
        0,
        0,
        0,
        0,
        1,
        1,
        0,
        0,
    ]


def test_lyrics_keep_english_word_boundaries() -> None:
    src = "1 2 3 4 |\n/L: sing- don't world! down,/"
    ss = parse_jianpu_scores(src)
    doc = scores_to_jianpu_document(ss, polyphony_mode="preserve")
    words = parse_jianpu_scores(doc.text)[0].measures[0].text_blocks
    assert [(x.text, x.start, x.duration) for x in words] == [
        (w, i, Fraction(1)) for i, w in enumerate(["sing-", "don't", "world!", "down,"])
    ]


def test_three_syllables_and_single_word() -> None:
    root = ET.fromstring(jianpu_to_musicxml("1 2 3 4 |\n/L: sing- ing- ly now/"))
    assert [word.findtext("syllabic") for word in root.findall(".//lyric")] == [
        "begin",
        "middle",
        "end",
        "single",
    ]
    converted = scores_to_jianpu_document(
        musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    )
    assert "sing- ing- ly now" in converted.text


def test_lyric_overflow_guard_does_not_disable_preview() -> None:
    src = "1 2 3 4 |\n/L: w春 q眠/"
    assert (
        parse_jianpu_parts(src, recover=True)[0].score.measures[0].events[0].lyric
        == "春"
    )
    assert prepare_playback(
        ExportMidiTextRequest(jianpu_text=src, playback_preview=True)
    )
    with pytest.raises(ValueError, match="歌词"):
        jianpu_to_musicxml(src)
    with pytest.raises(ValueError, match="歌词"):
        prepare_playback(ExportMidiTextRequest(jianpu_text=src))


def test_live_range_and_inherited_group() -> None:
    src = (
        '// @page 1\n// @part 1 name="A"\n'
        + r"\8+ \< 1 2 3 4 |"
        + '\n// @page 2\n// @part 1 name="A" group=3\n'
        + r"5 6 \8! 7 1 \! |"
    )
    for pos in ["1 2", "5 6"]:
        live = select_live_measure(src, src.index(pos)).score
        assert live.part_group == 3
        m = live.measures[0]
        assert len(m.ranges) == 2
        assert m.events[0].pitches[0].octave == 1


def test_group_order_with_disjoint_absences() -> None:
    src = '// @page 1\n// @part 1 name="A" group=1\n1 |\n// @part 2 name="C" group=3\n3 |\n// @page 2\n// @part 1 name="A"\n1 |\n// @part 2 name="B" group=2\n2 |'
    tracks = score_parts(parse_jianpu_scores(src))
    assert [[s.part_name for s in row] for row in tracks] == [
        ["A", "A"],
        ["B", "B"],
        ["C", "C"],
    ]


def test_independent_polyphonic_part_has_no_bracket() -> None:
    src = '// @part 1 name="A" group=0\n1 2 3 4 & 5 6 7 1 |'
    assert (
        "system-bracket group-brace"
        not in render_scores_a4_pages(parse_jianpu_scores(src))[0].svg
    )


def test_second_voice_xml_and_preserve_have_same_sounding_pitch() -> None:
    src = r"1 2 3 4 & \8+ \< 5 6 \8! 7 1 \! |"
    ss = musicxml_to_scores(jianpu_to_musicxml(src), target_key="C")
    text = scores_to_jianpu_document(ss, polyphony_mode="preserve").text
    a, b = parse_jianpu_scores(text)
    assert not a.measures[0].ranges
    assert len(b.measures[0].ranges) == 2
    assert [e.pitches[0].octave for e in b.measures[0].events] == [1, 1, 0, 0]


def test_live_later_part_lyrics_cursor() -> None:
    text = '// @part 1 name="A"\n1 2 3 4 | 5 6 7 1 |\n/L: 春 | 风/\n// @part 2 name="B"\n5 6 7 1 | 1 2 3 4 |\n/L: 秋 | 雨/'
    assert select_live_measure(text, text.index("秋")).initial_measure_number == 1
