from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import mido
import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.services.export.export_service import ExportService
from score_trans.services.render.main import render_scores_a4_publication_pages


def _convert(body: str) -> tuple[str, str]:
    xml = (
        '<score-partwise><part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>'
        + body
        + "</measure></part></score-partwise>"
    )
    text = scores_to_jianpu_document(
        musicxml_to_scores(xml), polyphony_mode="auto"
    ).text
    return text, render_scores_a4_publication_pages(parse_jianpu_scores(text))[0].svg


def _note(step: str, marks: str = "", *, chord: bool = False, voice: int = 1) -> str:
    return f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>4</octave></pitch><duration>1</duration><voice>{voice}</voice><type>quarter</type><notations>{marks}</notations></note>"


def _dir(mark: str, voice: int = 1) -> str:
    return f"<direction><direction-type>{mark}</direction-type><voice>{voice}</voice></direction>"


@pytest.mark.parametrize("mark", ["accent", "staccato", "fermata"])
def test_secondary_chord_marks(mark: str) -> None:
    tags = (
        "<fermata/>"
        if mark == "fermata"
        else f"<articulations><{mark}/></articulations>"
    )
    text, svg = _convert(_note("C") + _note("E", tags, chord=True))
    assert len(ET.fromstring(jianpu_to_musicxml(text)).findall(".//" + mark)) == 1
    assert f'data-mark="{mark}"' in svg


@pytest.mark.parametrize("secondary", [True, False])
def test_only_selected_pitch_is_tied(tmp_path: Path, secondary: bool) -> None:
    body = ""
    for side in ["start", "stop"]:
        tag = f'<tied type="{side}"/>'
        body += _note("C", "" if secondary else tag) + _note(
            "E", tag if secondary else "", chord=True
        )
    text, svg = _convert(body)
    assert 'class="tie"' in svg
    path = tmp_path / "tie.mid"
    ExportService().export_midi_scores(parse_jianpu_scores(text), path)
    notes = [m.note for m in mido.MidiFile(path) if m.type == "note_on" and m.velocity]
    assert sorted(notes) == ([60, 60, 64] if secondary else [60, 64, 64])


def test_cross_voice_slur_ends_at_note() -> None:
    start = _note("C", '<slur type="start" number="1"/>') + _note("D")
    stop = _note("E", voice=2) + _note("F", '<slur type="stop" number="1"/>', voice=2)
    text, svg = _convert(start + "<backup><duration>2</duration></backup>" + stop)
    result = ET.fromstring(jianpu_to_musicxml(text))
    assert [
        (n.findtext("pitch/step"), mark.get("type"))
        for n in result.findall(".//note")
        for mark in n.findall("notations/slur")
    ] == [("C", "start"), ("F", "stop")]
    assert "(" in text and ")" in text
    assert 'class="slur"' in svg and 'data-continuation="end"' not in svg


def test_voice_specific_dynamics() -> None:
    marks = _dir("<dynamics><p/></dynamics>") + _dir("<dynamics><ff/></dynamics>", 2)
    text, _ = _convert(
        marks
        + _note("C")
        + "<backup><duration>1</duration></backup>"
        + _note("E", voice=2)
    )
    assert {
        m.tag for m in ET.fromstring(jianpu_to_musicxml(text)).findall(".//dynamics/*")
    } == {"p", "ff"}
    assert r"\p 1" in text and r"\ff 3" in text


def test_sparse_voice_wedge() -> None:
    text, svg = _convert(
        _dir('<wedge type="crescendo"/>', 5)
        + _note("C", voice=5)
        + _dir('<wedge type="stop"/>', 5)
        + _note("D", voice=5)
    )
    assert [
        e.get("type")
        for e in ET.fromstring(jianpu_to_musicxml(text)).findall(".//wedge")
    ] == ["crescendo", "stop"]
    assert r"\<" in text and 'class="dynamic-wedge"' in svg


def test_octave_inside_triplet_keeps_sound() -> None:
    root = ET.fromstring(jianpu_to_musicxml("$123$ 4 5 6 |"))
    bar = root.find(".//measure")
    assert bar is not None
    for index, side in [(2, "stop"), (1, "down")]:
        bar.insert(
            list(bar).index(bar.findall("note")[index]),
            ET.fromstring(_dir(f'<octave-shift type="{side}" size="8"/>')),
        )
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"))
    text = scores_to_jianpu_document(scores).text
    result = ET.fromstring(jianpu_to_musicxml(text))
    assert [e.get("type") for e in result.findall(".//octave-shift")] == [
        "down",
        "stop",
    ]
    assert [e.text for e in result.findall(".//time-modification/actual-notes")][
        :1
    ] == ["3"]
    assert r"\8+" in text and r"\8!" in text
    assert [
        e.pitches[0].octave for e in parse_jianpu_scores(text)[0].measures[0].events
    ] == [0] * 6


def test_fractional_triplet_fragment_is_visible_without_changing_time() -> None:
    scores = parse_jianpu_scores("1/6$3$ 2/3$6$ |")
    svg = render_scores_a4_publication_pages(scores)[0].svg
    assert svg.count('class="tuplet-number"') == 2
    assert all(not e.tuplet_spans for e in scores[0].measures[0].events)


def test_wedge_with_implicit_end_voice() -> None:
    end = '<direction><direction-type><wedge type="stop"/></direction-type></direction>'
    text, svg = _convert(
        _dir('<wedge type="diminuendo"/>', 5)
        + _note("C", voice=5)
        + end
        + _note("D", voice=5)
    )
    assert r"\>" in text and 'class="dynamic-wedge"' in svg


def test_conflicting_dynamics_are_reported() -> None:
    from score_trans.utils.warnings import collect_warnings

    with collect_warnings() as warnings:
        text, _ = _convert(
            _dir("<dynamics><p/></dynamics>")
            + _dir("<dynamics><ff/></dynamics>")
            + _note("C")
        )
    assert r"\ff 1" in text
    assert any(w.key == "warning.conflictingDynamics" for w in warnings)


def test_octave_without_ending_keeps_pitch_and_warns() -> None:
    from score_trans.utils.warnings import collect_warnings

    with collect_warnings() as warnings:
        text, _ = _convert(_dir('<octave-shift type="down" size="8"/>') + _note("C"))
    assert r"\8+" not in text
    assert parse_jianpu_scores(text)[0].measures[0].events[0].pitches[0].octave == 0
    assert any(w.key == "warning.missingOctaveEnd" for w in warnings)


def test_cross_voice_slur_after_invalid_measure() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_parts

    score = parse_jianpu_parts("INVALID | (1 2 3 4 & 5 6 7) 1 |", recover=True)[0].score
    assert score.measures[0].syntax_error
    assert not score.measures[1].syntax_error
    assert 'class="slur"' in render_scores_a4_publication_pages([score])[0].svg


def test_chord_tie_keeps_pitch_across_changing_tied_subset() -> None:
    measures = []
    for i, (low, high) in enumerate(
        [([], ["start"]), (["start"], ["stop", "start"]), (["stop"], ["stop"])], 1
    ):

        def member(step: str, ends: list[str], chord: bool) -> str:
            marks = "".join(f'<tied type="{side}"/>' for side in ends)
            return (
                _note(step, marks, chord=chord)
                .replace("<duration>1", "<duration>4")
                .replace("quarter", "whole")
            )

        measures.append(
            f'<measure number="{i}"><attributes><divisions>1</divisions></attributes>'
            + member("C", low, False)
            + member("E", high, True)
            + "</measure>"
        )
    source = (
        '<score-partwise><part id="P1">'
        + "".join(measures)
        + "</part></score-partwise>"
    )
    text = scores_to_jianpu_document(
        musicxml_to_scores(source), polyphony_mode="auto"
    ).text
    result = ET.fromstring(jianpu_to_musicxml(text))
    expected = [
        {"E": {"start"}},
        {"E": {"start", "stop"}, "C": {"start"}},
        {"E": {"stop"}, "C": {"stop"}},
    ]
    for m, want in zip(result.findall(".//measure"), expected, strict=True):
        assert {
            n.findtext("pitch/step"): {t.get("type") for t in n.findall("tie")}
            for n in m.findall("note")
            if n.findall("tie")
        } == want
