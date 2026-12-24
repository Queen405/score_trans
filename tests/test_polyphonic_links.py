"""跨声线、跨谱表连线与延音端点的文本和 MusicXML 回归。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text


def _note(
    step: str,
    octave: int,
    duration: int,
    voice: int,
    staff: int = 1,
    *,
    slur: str | None = None,
    tie: str | None = None,
) -> str:
    kind = "whole" if duration == 4 else "half"
    tie_xml = f'<tie type="{tie}"/>' if tie else ""
    slur_xml = f'<notations><slur type="{slur}"/></notations>' if slur else ""
    return (
        f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration><voice>{voice}</voice><staff>{staff}</staff>"
        f"<type>{kind}</type>{tie_xml}{slur_xml}</note>"
    )


def _xml(notes: str, *, staves: int = 1) -> str:
    staff_xml = f"<staves>{staves}</staves>" if staves > 1 else ""
    return (
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Piano</part-name></score-part>'
        '</part-list><part id="P1"><measure number="1"><attributes>'
        f"<divisions>1</divisions>{staff_xml}<key><fifths>0</fifths></key>"
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        f"{notes}</measure></part></score-partwise>"
    )


def _assert_slurs_roundtrip(text: str) -> None:
    parts = parse_jianpu_parts(text)
    flags = [
        (event.slur_start, event.slur_stop)
        for part in parts
        for measure in part.score.measures
        for event in measure.events
        if event.slur_start or event.slur_stop
    ]
    assert flags == [(True, False), (False, True)]
    root = ET.fromstring(jianpu_to_musicxml(text))
    assert [slur.get("type") for slur in root.findall(".//slur")] == ["start", "stop"]


def test_cross_voice_slur_survives_preserve_text_and_export() -> None:
    notes = (
        _note("C", 5, 2, 1, slur="start")
        + _note("D", 5, 2, 1)
        + "<backup><duration>4</duration></backup>"
        + _note("E", 5, 2, 2)
        + _note("F", 5, 2, 2, slur="stop")
    )
    source = musicxml_to_scores(_xml(notes), target_key="auto")

    text = scores_to_jianpu_text(source, polyphony_mode="preserve")

    assert "(" in text and ")" in text
    _assert_slurs_roundtrip(text)


@pytest.mark.parametrize("mode", ["auto", "preserve"])
def test_cross_staff_slur_survives_text_and_export(mode: str) -> None:
    notes = (
        _note("C", 5, 4, 1, 1, slur="start")
        + "<backup><duration>4</duration></backup>"
        + _note("E", 4, 4, 5, 2, slur="stop")
    )
    source = musicxml_to_scores(_xml(notes, staves=2), target_key="auto")

    text = scores_to_jianpu_text(source, polyphony_mode=mode)

    assert "(" in text and ")" in text
    _assert_slurs_roundtrip(text)


@pytest.mark.parametrize("mode", ["auto", "preserve"])
def test_cross_voice_tie_does_not_change_attacks_or_leave_orphans(mode: str) -> None:
    notes = (
        _note("C", 4, 2, 1, tie="start")
        + _note("D", 4, 2, 1)
        + "<backup><duration>4</duration></backup>"
        + _note("C", 4, 2, 2, tie="stop")
        + _note("D", 4, 2, 2)
    )
    source = musicxml_to_scores(_xml(notes), target_key="auto")

    text = scores_to_jianpu_text(source, polyphony_mode=mode)

    assert "~" not in text
    root = ET.fromstring(jianpu_to_musicxml(text))
    assert root.findall(".//tie") == []
    assert root.findall(".//tied") == []
