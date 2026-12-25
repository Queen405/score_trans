"""大谱表 preserve 声线行不得跨原始 staff 错配。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_text


def _note(step: str, octave: int, duration: int, voice: int, staff: int) -> str:
    kind = "half" if duration == 2 else "quarter"
    return (
        f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration><voice>{voice}</voice><staff>{staff}</staff>"
        f"<type>{kind}</type></note>"
    )


def _piano_xml() -> str:
    upper_main = (
        _note("E", 5, 1, 1, 1) + _note("D", 5, 1, 1, 1) + _note("C", 5, 2, 1, 1)
    )
    upper_lower = _note("C", 4, 2, 2, 1) + _note("B", 3, 2, 2, 1)
    lower_main = _note("C", 3, 2, 5, 2) + _note("G", 2, 2, 5, 2)
    lower_lower = _note("F", 2, 2, 6, 2) + _note("A", 2, 2, 6, 2)
    backup = "<backup><duration>4</duration></backup>"
    return (
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Piano</part-name></score-part>'
        '</part-list><part id="P1"><measure number="1"><attributes>'
        "<divisions>1</divisions><staves>2</staves><key><fifths>0</fifths></key>"
        "<time><beats>4</beats><beat-type>4</beat-type></time>"
        '<clef number="1"><sign>G</sign><line>2</line></clef>'
        '<clef number="2"><sign>F</sign><line>4</line></clef></attributes>'
        f"{upper_main}{backup}{upper_lower}{backup}{lower_main}{backup}{lower_lower}"
        "</measure></part></score-partwise>"
    )


def test_preserve_rows_never_mix_voices_from_different_staves() -> None:
    source = musicxml_to_scores(_piano_xml(), target_key="auto")
    text = scores_to_jianpu_text(source, polyphony_mode="preserve")

    root = ET.fromstring(jianpu_to_musicxml(text))
    parts = root.findall("part")

    assert text.count("// @part") == 4
    assert len(parts) == 4
    assert all(part.find("measure/attributes/staves") is None for part in parts)
    pitches = [
        [
            (note.findtext("pitch/step"), int(note.findtext("pitch/octave") or 0))
            for note in part.findall("measure/note")
            if note.find("pitch") is not None
        ]
        for part in parts
    ]
    assert pitches == [
        [("E", 5), ("D", 5), ("C", 5)],
        [("C", 4), ("B", 3)],
        [("C", 3), ("G", 2)],
        [("F", 2), ("A", 2)],
    ]
