from __future__ import annotations

from fractions import Fraction
from xml.etree import ElementTree as ET

import pytest

from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.services.render.main import render_scores_a4_pages


@pytest.mark.parametrize(
    ("sign", "delta"), [("8+", 1), ("8-", -1), ("15+", 2), ("15-", -2)]
)
def test_ranges_keep_written_and_sounding_pitch(sign: str, delta: int) -> None:
    text = rf"\< \{sign} 1 2 3 4 | 5 \8! 6 7 1 \! |"
    scores = parse_jianpu_scores(text)
    assert not validate_jianpu_document(text)[0]
    assert [e.pitches[0].octave for m in scores[0].measures for e in m.events] == [
        delta
    ] * 5 + [0] * 3
    svg = render_scores_a4_pages(scores)[0].svg
    assert "dynamic-wedge" in svg and svg.count('class="octave-hook"') == 1
    assert "loco" not in svg
    xml = scores_to_musicxml(scores)
    root = ET.fromstring(xml)
    assert root.findtext(".//pitch/octave") == str(4 + delta)
    assert [w.get("type") for w in root.findall(".//wedge")] == ["crescendo", "stop"]
    out = scores_to_jianpu_document(
        musicxml_to_scores(xml, target_key="C"), polyphony_mode="preserve"
    ).text
    parsed = parse_jianpu_scores(out)
    assert [
        e.pitches[0].octave for m in parsed[0].measures for e in m.events if e.pitches
    ] == [delta] * 5 + [0] * 3


def test_unclosed_range_stays_in_first_bar() -> None:
    text = r"1 \> 2 3 4 | 5 6 7 1 |"
    assert validate_jianpu_document(text)[0][0].start == 2
    m, n = parse_jianpu_parts(text, recover=True)[0].score.measures
    assert m.syntax_error and m.ranges[0].end == 4 and not n.ranges


def test_mixed_lyrics_and_voice_fill() -> None:
    s = parse_jianpu_scores("1=C\n4/4\nq1 q2 3 |\n/L: q{sing} q{we} 春/")
    s[0].measures[0].duration = Fraction(2)
    text = scores_to_jianpu_document(s, polyphony_mode="preserve").text
    m = parse_jianpu_scores(text)[0].measures[0]
    assert m.span_duration == 4
    assert [e.lyric for e in m.events[:3]] == ["sing", "we", "春"]
    assert all(e.kind == "rest" for e in m.events[3:])


def test_part_owns_lyrics_and_extender() -> None:
    text = (
        '// @part 1 name="A"\n1 2 3 4 |\n// @part 2 name="B"\n5 6 7 1 |\n/L: h春 风 雨/'
    )
    a, b = parse_jianpu_scores(text)
    assert not a.measures[0].text_blocks
    assert b.measures[0].events[0].lyric == "春"
    assert 'class="lyric-extend"' in render_scores_a4_pages([a, b])[0].svg


def test_cross_page_range_pairs_by_part() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n'
        + r"\< 1 2 3 4 |"
        + '\n// @page 2\n// @part 1 name="A"\n'
        + r"5 6 7 1 \! |"
    )
    a, b = parse_jianpu_scores(text)
    assert (
        a.measures[0].ranges[0].finish
        == b.measures[0].ranges[0].progress
        == Fraction(1, 2)
    )


def test_wedge_source_anchors_survive_reparse() -> None:
    from score_trans.domain.sources.provenance import apply_text_anchors_to_parts

    xml = scores_to_musicxml(parse_jianpu_scores(r"\< 1 2 3 4 \! |")).replace(
        "<direction>", '<direction id="st__wg-s2-i42-start">', 1
    )
    doc = scores_to_jianpu_document(musicxml_to_scores(xml), polyphony_mode="preserve")
    assert any(a.source_id == "s2:i42" and a.role == "wedge" for a in doc.anchors)
    parts = parse_jianpu_parts(doc.text)
    apply_text_anchors_to_parts(parts, doc.anchors)
    svg = render_scores_a4_pages([p.score for p in parts])[0].svg
    assert 'data-source-ids="s2:i42"' in svg


def test_overlapping_voices_and_midi(tmp_path) -> None:
    import mido
    from score_trans.services.export.export_service import ExportService

    scores = parse_jianpu_scores(r"\8+ 1 2 \8! 3 4 & \> 1 2 3 4 \! |")
    ExportService().export_midi_scores(scores, tmp_path / "range.mid")
    notes = [
        m.note
        for m in mido.MidiFile(tmp_path / "range.mid")
        if m.type == "note_on" and m.velocity
    ]
    assert sorted(notes) == [60, 62, 64, 64, 65, 65, 72, 74]


@pytest.mark.parametrize("mark", [r"\<@1", r"\>^@1/2", r"\!@3", r"\8+@1", r"\8!@2"])
def test_offset_suffix_is_rejected(mark: str) -> None:
    source = f"1 {mark} 2 3 4 |"
    assert validate_jianpu_document(source)[0]
    with pytest.raises(ValueError):
        parse_jianpu_scores(source)


def test_range_boundaries_inside_bar_round_trip() -> None:
    source = r"1 \< 2 \8+ 3 \8! \! 4 |"
    doc = scores_to_jianpu_document(parse_jianpu_scores(source))
    assert source in doc.text
    bars = parse_jianpu_scores(doc.text)[0].measures
    assert sorted((s.sign, s.start, s.end) for s in bars[0].ranges) == [
        ("8+", 2, 3),
        ("<", 1, 3),
    ]


def test_fractional_wedge_snaps_to_notes() -> None:
    scores = parse_jianpu_scores(r"\< 1 2 3 4 \! |")
    start, stop = scores[0].measures[0].text_blocks
    start.start = Fraction(9, 8)
    stop.start = Fraction(23, 8)
    text = scores_to_jianpu_document(scores, polyphony_mode="preserve").text
    assert r"1 \< 2 3 \! 4 |" in text


@pytest.mark.parametrize(
    ("body", "obstacle"),
    [
        (r"\<^ [3+5,+1,] [4+7,+5,] \! |", "note"),
        (r"3~ \>^ ($~3 4 5$ $456$) \! |", "tuplet-number"),
    ],
)
def test_upper_wedge_clears_music(body: str, obstacle: str) -> None:
    page = render_scores_a4_pages(parse_jianpu_scores(body))[0]
    root = ET.fromstring(page.svg)
    wedge_bottom = max(
        float(n.get(k))
        for n in root.iter()
        if n.get("class") == "dynamic-wedge"
        for k in ("y1", "y2")
    )
    top = min(
        float(n.attrib["data-bbox"].split()[1])
        for n in root.iter()
        if n.get("class") == obstacle
    )
    scale = next(
        float(n.attrib["transform"].split("scale(")[1].split(")")[0])
        for n in root.iter()
        if n.get("transform", "").startswith("scale(")
    )
    assert top - wedge_bottom * scale >= 6


@pytest.mark.parametrize("sign", ["<", ">"])
def test_same_row_wedge_is_one_pair_across_bars(sign: str) -> None:
    score = parse_jianpu_scores(rf"1 \{sign}^ 2 3 4 | 5 6 7 1 | 1 2 \! 3 4 |")
    root = ET.fromstring(render_scores_a4_pages(score)[0].svg)
    lines = [n for n in root.iter() if n.get("class") == "dynamic-wedge"]
    assert len(lines) == 2
    assert (
        sum(
            float(lines[0].attrib["x1"])
            < float(n.attrib["x1"])
            < float(lines[0].attrib["x2"])
            for n in root.iter()
            if n.get("class") == "measure"
        )
        == 2
    )


def test_separate_wedges_share_no_line_across_system_break() -> None:
    from score_trans.services.render.options import A4LayoutOptions

    scores = parse_jianpu_scores(r"\< 1 2 3 4 | 1 2 3 4 | 1 2 3 4 | 1 2 \! \> 3 4 \! |")
    page = render_scores_a4_pages(
        scores, layout=A4LayoutOptions(measures_per_system=3)
    )[0]
    assert page.svg.count('class="dynamic-wedge"') == 6


@pytest.mark.parametrize("side", ["_", "^", ""])
def test_overfull_wedge_keeps_actual_end_and_only_meter_warning(side: str) -> None:
    text = rf"2/4 \<{side} q5 q3 q5 q6 q5 q6 \!{side}|"
    issues = validate_jianpu_document(text, check_measure_durations=True)[0]
    assert len(issues) == 1 and "超拍" in issues[0].message
    scores = parse_jianpu_scores(text)
    (segment,) = scores[0].measures[0].ranges
    assert (segment.start, segment.end, segment.above) == (0, 3, side == "^")
    assert render_scores_a4_pages(scores)[0].svg.count('class="dynamic-wedge"') == 2


@pytest.mark.parametrize("stop", [r"\!_", r"\!^"])
def test_orphan_wedge_reports_the_whole_token_once(stop: str) -> None:
    issues = validate_jianpu_document(f"1 2 3 4 {stop}|")[0]
    assert len(issues) == 1 and stop in issues[0].message


def test_cross_bar_wedge_includes_extra_beats() -> None:
    first, second = parse_jianpu_scores(r"2/4 1 2 3 \>^ 4 | 5 \! 6 |")[0].measures
    assert first.ranges[0].end == 4
    assert first.ranges[0].finish == second.ranges[0].progress == Fraction(1, 2)


def test_xml_wedge_writes_placement_only_on_opening() -> None:
    xml = scores_to_musicxml(parse_jianpu_scores(r"\>^ 1 2 3 4 \!^ |"))
    doc = scores_to_jianpu_document(musicxml_to_scores(xml))
    assert doc.text.splitlines()[-1] == r"\>^ 1 2 3 4 \! |"
