from __future__ import annotations

from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.services.render.main import render_scores_a4_pages


def _render_text(text: str) -> str:
    scores = [part.score for part in parse_jianpu_parts(text)]
    return render_scores_a4_pages(scores)[0].svg


def test_default_lyric_duration_spans_intermediate_note_onsets() -> None:
    svg = _render_text(
        "1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1' |\n/L: q{春} q0 q{风} q0 q{细} q0 q{雨} q0/"
    )

    assert svg.count('class="lyric-extend"') >= 2


def test_event_lyric_without_textblock_duration_keeps_extender() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    score.measures[0].events[0].lyric = "春"

    svg = render_scores_a4_pages([score])[0].svg

    assert svg.count('class="lyric-extend"') == 1


def test_musicxml_lyric_keeps_extender_beyond_host_note() -> None:
    xml = """<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type><lyric><text>春</text></lyric></note>
    <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    <note><pitch><step>F</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>"""
    scores = musicxml_to_scores(xml, target_key="auto")

    svg = render_scores_a4_pages(scores)[0].svg

    assert svg.count('class="lyric-extend"') == 1


def test_lyric_extender_stops_at_rest() -> None:
    svg = _render_text("1=C\n4/4\n1 0 2 3 |\n/L: w{春}/")

    assert 'class="lyric-extend"' not in svg


def test_hyphenated_syllable_keeps_hyphen_at_measure_boundary() -> None:
    svg = _render_text(
        "1=C\n4/4\n1 2 3 4 | 1 2 3 4 |\n/L: q{be-} q0 q0 q0 | q{gin} q0 q0 q0/"
    )

    assert svg.count('class="lyric-hyphen"') == 1
