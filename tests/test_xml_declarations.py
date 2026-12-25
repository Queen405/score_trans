"""MusicXML 分谱声明隔离、跨页继承与调号/拍号/divisions 健壮性回归。

覆盖审查记录 chord-harmony-review.md 中 M2 与 M7：跨分谱调拍泄漏、
跨页按分谱继承、非法 fifths / meter / divisions 不崩溃且保留前一个有效状态。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from score_trans.domain.omr.measures import measure_grid
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.score.voices import measure_is_polyphonic
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_text,
)
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.models.score import DocumentState
from score_trans.utils.warnings import collect_warnings


def _attrs(
    *,
    divisions: int | str | None = None,
    fifths: int | str | None = None,
    beats: int | str | None = None,
    beat_type: int | str | None = 4,
    clef: bool = False,
) -> str:
    if divisions is None and fifths is None and beats is None and not clef:
        return ""
    parts = ["<attributes>"]
    if divisions is not None:
        parts.append(f"<divisions>{divisions}</divisions>")
    if fifths is not None:
        parts.append(f"<key><fifths>{fifths}</fifths></key>")
    if beats is not None:
        parts.append(
            f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
        )
    if clef:
        parts.append("<clef><sign>G</sign><line>2</line></clef>")
    parts.append("</attributes>")
    return "".join(parts)


def _note(
    step: str,
    octave: int,
    duration: int,
    *,
    kind: str = "quarter",
    voice: str | None = None,
    chord: bool = False,
) -> str:
    voice_xml = f"<voice>{voice}</voice>" if voice else ""
    chord_xml = "<chord/>" if chord else ""
    return (
        f"<note>{chord_xml}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration>{voice_xml}<type>{kind}</type></note>"
    )


def _measure(number: int, attrs: str, notes: str) -> str:
    return f'<measure number="{number}">{attrs}{notes}</measure>'


def _xml(parts: list[str]) -> str:
    part_list = "".join(
        f'<score-part id="P{i}"><part-name>P{i}</part-name></score-part>'
        for i in range(1, len(parts) + 1)
    )
    return (
        '<score-partwise version="4.0"><part-list>'
        f"{part_list}</part-list>{''.join(parts)}</score-partwise>"
    )


def test_key_change_does_not_leak_to_other_parts() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=1, fifths=0, beats=4), _note("C", 4, 4))
            + _measure(2, _attrs(fifths=1), _note("G", 4, 4))
            + "</part>",
            '<part id="P2">'
            + _measure(1, _attrs(divisions=1, fifths=0, beats=4), _note("C", 4, 4))
            + _measure(2, "", _note("D", 4, 4))
            + "</part>",
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert [(m.source_key, m.target_key) for m in scores[0].measures] == [
        ("C", "C"),
        ("G", "G"),
    ]
    assert [(m.source_key, m.target_key) for m in scores[1].measures] == [
        ("C", "C"),
        ("C", "C"),
    ]
    assert [p.degree for e in scores[1].measures[1].events for p in e.pitches] == [2]
    assert "1=G" not in score_to_jianpu_text(scores[1])


def test_missing_divisions_do_not_leak_to_other_parts() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=4, fifths=0, beats=4), _note("C", 4, 4))
            + "</part>",
            '<part id="P2">'
            + _measure(1, _attrs(fifths=0, beats=4), _note("D", 4, 1))
            + "</part>",
        ]
    )

    scores = musicxml_to_scores(xml, target_key="auto")

    assert scores[0].measures[0].events[0].duration == 1
    assert scores[1].measures[0].events[0].duration == 1


def test_meter_change_does_not_leak_to_other_parts() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=4, fifths=0, beats=4),
                _note("C", 4, 16, kind="whole"),
            )
            + _measure(
                2,
                _attrs(beats=3),
                _note("C", 4, 4) + _note("D", 4, 4) + _note("E", 4, 4),
            )
            + "</part>",
            '<part id="P2">'
            + _measure(
                1,
                _attrs(divisions=4, fifths=0, beats=4),
                _note("C", 4, 16, kind="whole"),
            )
            + _measure(2, "", _note("D", 4, 16, kind="whole"))
            + "</part>",
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert scores[1].measures[1].beats_per_measure == 4
    assert not any(
        "超拍" in error for m in scores[1].measures for error in m.validation_errors
    )


def test_export_import_does_not_leak_key_between_parts() -> None:
    text = (
        '// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 |\n1=G\n5 6 7 1 |\n'
        '// @part 2 name="B"\n1=C\n4/4\n1 2 3 4 |\n5 6 7 1 |\n'
    )
    original = [part.score for part in parse_jianpu_parts(text)]
    restored = musicxml_to_scores(scores_to_musicxml(original), target_key="auto")
    assert [(m.source_key, m.target_key) for m in restored[1].measures] == [
        ("C", "C"),
        ("C", "C"),
    ]
    assert [
        [p.degree for e in m.events for p in e.pitches] for m in restored[1].measures
    ] == [
        [1, 2, 3, 4],
        [5, 6, 7, 1],
    ]


def test_cross_page_key_inheritance_stays_per_part() -> None:
    page1 = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=1, fifths=0, beats=4), _note("C", 4, 4))
            + _measure(2, _attrs(fifths=1), _note("G", 4, 4))
            + "</part>",
            '<part id="P2">'
            + _measure(1, _attrs(divisions=1, fifths=0, beats=4), _note("C", 4, 4))
            + "</part>",
        ]
    )
    page2 = _xml(['<part id="P2">' + _measure(3, "", _note("D", 4, 4)) + "</part>"])
    state = DocumentState()
    musicxml_to_scores(page1, target_key="auto", document_state=state)
    next_page = musicxml_to_scores(page2, target_key="auto", document_state=state)
    measure = next_page[0].measures[0]
    assert (measure.source_key, measure.target_key) == ("C", "C")
    assert [p.degree for e in measure.events for p in e.pitches] == [2]


def test_invalid_fifths_keeps_previous_key_without_crashing() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=1, fifths=1, beats=4), _note("G", 4, 4))
            + _measure(2, _attrs(fifths="abc"), _note("D", 4, 4))
            + "</part>"
        ]
    )
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(xml, target_key="auto")
    assert scores[0].measures[1].source_key == "G"
    assert any(item.key == "warning.invalidFifths" for item in warnings)

    out_of_range = xml.replace(">abc<", ">9<")
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(out_of_range, target_key="auto")
    assert scores[0].measures[1].source_key == "G"
    assert any(item.key == "warning.invalidFifths" for item in warnings)


def test_invalid_divisions_and_meter_keep_previous_state() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=2, fifths=0, beats=4), _note("C", 4, 4))
            + _measure(
                2,
                _attrs(divisions="abc", beats=3, beat_type="x"),
                _note("D", 4, 4),
            )
            + "</part>"
        ]
    )
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(xml, target_key="auto")
    measure = scores[0].measures[1]
    assert (measure.source_key, measure.beats_per_measure, measure.beat_type) == (
        "C",
        4,
        4,
    )
    assert any(item.key == "warning.invalidDivisions" for item in warnings)
    assert any(item.key == "warning.invalidMeter" for item in warnings)


def test_omr_placeholder_uses_missing_parts_own_meter() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=2, fifths=0, beats=4), _note("C", 4, 8))
            + _measure(2, _attrs(beats=3), _note("D", 4, 6))
            + _measure(3, _attrs(beats=4), _note("E", 4, 8))
            + "</part>",
            '<part id="P2">'
            + _measure(1, _attrs(divisions=2, fifths=0, beats=4), _note("C", 4, 8))
            + _measure(3, _attrs(beats=4), _note("E", 4, 8))
            + "</part>",
        ]
    )
    root = ET.fromstring(xml)
    parts = root.findall("part")
    grid = measure_grid([parts], "")
    inserted = parts[1].findall("measure")[1]
    assert inserted.findtext("attributes/time/beats") == "4"
    assert inserted.findtext("attributes/time/beat-type") == "4"
    assert inserted.findtext("note/duration") == "8"
    assert inserted.find("note/rest") is not None
    assert grid[0][1].meter == (3, 4)


def test_split_measure_start_attributes_apply_key_and_meter() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=1, fifths=0, beats=4), _note("C", 4, 4))
            + _measure(
                2,
                _attrs(divisions=1) + _attrs(fifths=1),
                _note("D", 4, 4),
            )
            + _measure(3, "", _note("E", 4, 4))
            + "</part>"
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert [m.source_key for m in scores[0].measures] == ["C", "G", "G"]
    assert [p.degree for e in scores[0].measures[1].events for p in e.pitches] == [5]
    assert [p.degree for e in scores[0].measures[2].events for p in e.pitches] == [6]


def test_mid_measure_key_change_keeps_current_measure_and_warns() -> None:
    mid = "<attributes><key><fifths>1</fifths></key></attributes>"
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=4, fifths=0, beats=4),
                _note("C", 4, 16, kind="whole"),
            )
            + _measure(
                2,
                "",
                _note("C", 4, 4)
                + mid
                + _note("D", 4, 4)
                + _note("E", 4, 4)
                + _note("F", 4, 4),
            )
            + _measure(3, "", _note("G", 4, 4))
            + "</part>"
        ]
    )
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(xml, target_key="auto")
    measure = scores[0].measures[1]
    assert (measure.source_key, measure.target_key) == ("C", "C")
    assert [p.degree for e in measure.events for p in e.pitches] == [1, 2, 3, 4]
    following = scores[0].measures[2]
    assert (following.source_key, following.target_key) == ("G", "G")
    assert any(item.key == "warning.midMeasureAttributes" for item in warnings)


def test_mid_measure_divisions_update_following_durations() -> None:
    mid = "<attributes><divisions>4</divisions></attributes>"
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(1, _attrs(divisions=2, fifths=0, beats=4), _note("C", 4, 8))
            + _measure(
                2,
                "",
                _note("C", 4, 2)
                + mid
                + _note("D", 4, 4)
                + _note("E", 4, 4)
                + _note("F", 4, 4),
            )
            + "</part>"
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert [str(e.duration) for e in scores[0].measures[1].events] == [
        "1",
        "1",
        "1",
        "1",
    ]
    assert not any(
        "超拍" in error for m in scores[0].measures for error in m.validation_errors
    )


def test_mid_measure_meter_change_applies_from_next_measure() -> None:
    mid = (
        "<attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>"
    )
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=4, fifths=0, beats=4),
                _note("C", 4, 16, kind="whole"),
            )
            + _measure(
                2,
                "",
                _note("C", 4, 4)
                + mid
                + _note("D", 4, 4)
                + _note("E", 4, 4)
                + _note("F", 4, 4),
            )
            + _measure(
                3,
                "",
                _note("G", 4, 4) + _note("A", 4, 4) + _note("B", 4, 4),
            )
            + "</part>"
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert scores[0].measures[1].beats_per_measure == 4
    assert scores[0].measures[2].beats_per_measure == 3
    assert not any(
        "超拍" in error for m in scores[0].measures for error in m.validation_errors
    )


def test_missing_voice_overlap_starts_stream_after_backup() -> None:
    backup = "<backup><duration>2</duration></backup>"
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=1, fifths=0, beats=4),
                _note("C", 5, 1)
                + _note("D", 5, 1)
                + backup
                + _note("C", 3, 2)
                + _note("G", 3, 2),
            )
            + "</part>"
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    measure = scores[0].measures[0]
    assert measure_is_polyphonic(measure)
    text = scores_to_jianpu_text(scores)
    assert "&" in text
    reparsed = parse_jianpu_score(text)
    assert not any(
        "超拍" in error for m in reparsed.measures for error in m.validation_errors
    )


def test_missing_voice_sequential_notes_stay_single_lane() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=1, fifths=0, beats=4),
                _note("C", 5, 1)
                + _note("D", 5, 1)
                + _note("E", 5, 1)
                + _note("F", 5, 1),
            )
            + "</part>"
        ]
    )
    scores = musicxml_to_scores(xml, target_key="auto")
    assert not measure_is_polyphonic(scores[0].measures[0])
    text = scores_to_jianpu_text(scores)
    assert "&" not in text
    assert "超拍" not in text


def _note_timing(score) -> list[tuple]:
    return sorted(
        (
            measure_index,
            event.start or 0,
            event.duration,
            pitch.degree,
            pitch.octave,
            pitch.accidental,
        )
        for measure_index, measure in enumerate(score.measures)
        for event in measure.events
        for pitch in event.pitches
    )


@pytest.mark.parametrize(
    ("first_voice", "second_voice"), [(None, None), ("1", None), ("1", "1")]
)
def test_overlapping_backup_streams_roundtrip_without_voice_tags(
    first_voice: str | None, second_voice: str | None
) -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=1, fifths=0, beats=4),
                _note("C", 5, 2, kind="half", voice=first_voice)
                + _note("D", 5, 2, kind="half", voice=first_voice)
                + "<backup><duration>4</duration></backup>"
                + _note("C", 3, 2, kind="half", voice=second_voice)
                + _note("G", 3, 2, kind="half", voice=second_voice),
            )
            + "</part>"
        ]
    )
    source = musicxml_to_scores(xml, target_key="auto")
    text = scores_to_jianpu_text(source)
    reparsed = parse_jianpu_score(text)
    assert "&" in text
    assert _note_timing(reparsed) == _note_timing(source[0])
    restored = musicxml_to_scores(scores_to_musicxml([reparsed]), target_key="auto")
    assert _note_timing(restored[0]) == _note_timing(source[0])


def test_mixed_duration_chord_does_not_create_extra_voice() -> None:
    xml = _xml(
        [
            '<part id="P1">'
            + _measure(
                1,
                _attrs(divisions=4, fifths=0, beats=4),
                _note("C", 4, 16, kind="whole", voice="1")
                + _note("E", 4, 8, kind="half", voice="1", chord=True)
                + "<backup><duration>16</duration></backup>"
                + _note("C", 3, 16, kind="whole", voice="2"),
            )
            + "</part>"
        ]
    )
    with collect_warnings() as warnings:
        scores = musicxml_to_scores(xml, target_key="auto")
    assert not any(
        ":chord:" in (event.voice or "") for event in scores[0].measures[0].events
    )
    auto = scores_to_jianpu_text(scores)
    preserved = scores_to_jianpu_text(scores, polyphony_mode="preserve")
    assert auto.count("&") == 1
    assert preserved.count("// @part") == 2
    assert any(item.key == "warning.chordDuration" for item in warnings)
