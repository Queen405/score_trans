from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.models.score import (
    Beam,
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render import (
    RenderOptions,
)
from score_trans.services.render.engraving.beams import (  # noqa: E402
    _draw_rhythm_lines,
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    _Anchor,
)
from score_trans.services.render.engraving.scene import (
    BBox,
    PublicationScene,
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
    render_scores_a4_pages,
)

from tests.fixtures.render_helpers import (
    _root,
    _translate,
)


@pytest.mark.parametrize("source_split", [None, False, True])
def test_sextuplet_respects_its_beam_group_across_a_beat(
    source_split: bool | None,
) -> None:
    ordinary = [
        Event("note", Fraction(1, 4), [JianpuPitch(4)], start=Fraction(i, 4))
        for i in (0, 1, 6, 7, 8, 9, 10, 11)
    ]
    triplet = [
        Event(
            "note",
            Fraction(1, 6),
            [JianpuPitch(3)],
            start=Fraction(1, 2) + Fraction(i, 6),
            tuplet_id="six",
            tuplet_count=6,
            tuplet_index=i,
        )
        for i in range(6)
    ]
    if source_split is not None:
        statuses = (
            ("begin", "continue", "end", "begin", "continue", "end")
            if source_split
            else ("begin", "continue", "continue", "continue", "continue", "end")
        )
        for event, status in zip(triplet, statuses, strict=True):
            event.beams = [Beam("1", status), Beam("2", status)]
    events = sorted(ordinary + triplet, key=lambda event: event.start)
    anchors = [
        _Anchor(i * 30.0, 70.0, BBox(0, 0, 0, 0), event)
        for i, event in enumerate(events)
    ]
    scene = PublicationScene(500, 140, 0)
    _draw_rhythm_lines(
        scene,
        anchors,
        style=PublicationStyle(break_beams_at_beat=True),
        beat_boundaries=[Fraction(i) for i in range(4)],
    )
    spans = [
        (float(node.attrs["x1"]), float(node.attrs["x2"]))
        for node in scene.nodes
        if node.attrs.get("class") == "duration-line beam-line"
    ]
    # Each level has three ordinary runs. The six notes have one run
    # unless the input explicitly supplies two, even within the same tuplet.
    assert len(spans) == (10 if source_split else 8)
    assert sum(start < 135 < end for start, end in spans) == (0 if source_split else 2)
    assert not any(start < 285 < end for start, end in spans)


def test_svg_hides_wedge_endpoints_without_removing_musicxml_directions() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes><divisions>1</divisions></attributes>
        <direction><direction-type><wedge type="crescendo" number="2"/></direction-type></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
        <direction><direction-type><wedge type="continue" number="2"/></direction-type></direction>
        <note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
        <direction><direction-type><wedge type="stop" number="2"/></direction-type></direction>
        <direction><direction-type><words>wedge stop</words></direction-type></direction>
      </measure></part>
    </score-partwise>
    """
    scores = musicxml_to_scores(xml)
    page = render_scores_a4_pages(scores)[0]
    annotations = [
        node.attrib["aria-label"]
        for node in _root(page.svg).iter()
        if node.get("class") == "annotation"
    ]
    assert "cresc." not in annotations
    assert page.svg.count('class="dynamic-wedge"') == 2
    assert "wedge continue" not in annotations
    assert annotations.count("wedge stop") == 1  # The explicit words are kept.
    exported = ET.fromstring(scores_to_musicxml(scores))
    assert [wedge.attrib for wedge in exported.findall(".//wedge")] == [
        {"type": "crescendo", "number": "2"},
        {"type": "continue", "number": "2"},
        {"type": "stop", "number": "2"},
    ]


def test_live_render_follows_break_beams_option() -> None:
    """即时渲染（render_score_svg 路径）随 RenderOptions.break_beams_at_beat 生效。"""
    score = parse_jianpu_score("1=C\n4/4\nq1 q2 q3 q4 q5 q6 q7 q1 |")

    off_svg = render_score_svg(score, RenderOptions(break_beams_at_beat=False))
    on_svg = render_score_svg(score, RenderOptions(break_beams_at_beat=True))

    off_root = _root(off_svg)
    on_root = _root(on_svg)
    off_beams = [
        node
        for node in off_root.iter()
        if "duration-line" in node.attrib.get("class", "")
    ]
    on_beams = [
        node
        for node in on_root.iter()
        if "duration-line" in node.attrib.get("class", "")
    ]
    assert len(off_beams) == 1
    assert len(on_beams) == 4


def test_simultaneous_independent_voices_remain_distinct_and_do_not_overlap() -> None:
    """复调小节的多 voice 渲染为上下两排：垂直分离、同 onset 水平对齐。"""
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            start=Fraction(0),
            voice="1",
            source_ids=["voice-1"],
        ),
        Event(
            kind="rest",
            duration=Fraction(1, 2),
            start=Fraction(0),
            voice="2",
            source_ids=["voice-2"],
        ),
    ]
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=events)])

    root = _root(render_score_svg(score))
    anchors = [
        node for node in root.iter() if "source-anchor" in node.attrib.get("class", "")
    ]
    by_source = {
        node.attrib["data-source-ids"]: [
            float(value) for value in node.attrib["data-bbox"].split()
        ]
        for node in anchors
    }

    assert set(by_source) == {"voice-1", "voice-2"}
    v1_box = by_source["voice-1"]
    v2_box = by_source["voice-2"]
    # 垂直分离：voice 2 排在 voice 1 下方
    assert v2_box[1] > v1_box[1]
    # 同一 onset 水平对齐（比较中心点：不同字形的 ink 左边缘本就不同）
    assert v1_box[0] + v1_box[2] / 2 == pytest.approx(
        v2_box[0] + v2_box[2] / 2, abs=1.0
    )
    # 小节线延伸到下排声线之下
    barlines = [
        node
        for node in root.iter()
        if node.tag.endswith("line") and "measure" in node.attrib.get("class", "")
    ]
    assert barlines
    bar_bottom = max(float(node.attrib["y2"]) for node in barlines)
    assert bar_bottom >= v2_box[1]


@pytest.mark.parametrize("repeat_end", [False, True])
def test_polyphonic_measure_renders_two_lanes_with_aligned_onsets(
    repeat_end: bool,
) -> None:
    """休止加和弦与低音各占一行，右端保留两条小节线之间的留白。"""
    events = [
        # lane 1：四分休止 + 三个四分音符
        Event(kind="rest", duration=Fraction(1), start=Fraction(0), voice="1"),
        *[
            Event(
                kind="note",
                duration=Fraction(1),
                pitches=[JianpuPitch(1), JianpuPitch(3)],
                start=Fraction(index),
                voice="1",
                source_ids=[f"chord-{index}"],
            )
            for index in (1, 2, 3)
        ],
        # lane 2：全音符（低音）
        Event(
            kind="note",
            duration=Fraction(4),
            pitches=[JianpuPitch(1, octave=-1)],
            start=Fraction(0),
            voice="2",
            source_ids=["bass"],
        ),
    ]
    score = JianpuScore(
        part_name="Piano",
        measures=[
            Measure("1", duration=Fraction(4), events=events, repeat_end=repeat_end)
        ],
    )

    root = _root(render_score_svg(score))
    anchors = [
        node for node in root.iter() if "source-anchor" in node.attrib.get("class", "")
    ]
    by_source = {
        node.attrib["data-source-ids"]: [
            float(value) for value in node.attrib["data-bbox"].split()
        ]
        for node in anchors
        if node.attrib.get("data-source-ids")
    }
    assert set(by_source) == {"chord-1", "chord-2", "chord-3", "bass"}
    lane1_y = by_source["chord-1"][1]
    bass_box = by_source["bass"]
    # 垂直分离
    assert bass_box[1] > lane1_y
    # 全音符的起始 onset（0）与 lane 1 的休止符同 x：休止符没有 source_ids，
    # 用 lane 1 第一个和弦（onset 1）验证 x 单调递增即可
    assert by_source["chord-1"][0] < by_source["chord-2"][0] < by_source["chord-3"][0]
    barline_class = "repeat-barline" if repeat_end else "terminal-barline"
    barlines = [
        node for node in root.iter() if barline_class in node.attrib.get("class", "")
    ]
    right_x = max(float(node.attrib["x1"]) for node in barlines)
    segments = sorted(
        (float(node.attrib["y1"]), float(node.attrib["y2"]))
        for node in barlines
        if float(node.attrib["x1"]) == right_x
    )
    assert len(segments) == 2
    assert segments[0][1] < segments[1][0]
    if repeat_end:
        dots = [
            float(node.attrib["cy"])
            for node in root.iter()
            if node.attrib.get("class") == "repeat-dot"
        ]
        assert len(dots) == 4
        assert all(
            sum(top <= dot <= bottom for dot in dots) == 2 for top, bottom in segments
        )
    for segment, source in zip(segments, ("chord-1", "bass"), strict=True):
        anchor = next(
            node for node in anchors if node.attrib.get("data-source-ids") == source
        )
        baseline = max(
            _translate(note)[1] for note in anchor if note.attrib.get("class") == "note"
        )
        assert segment[0] <= baseline <= segment[1]
    assert any(node.attrib.get("class") == "system-connector" for node in root.iter())
    bracket = next(
        node
        for node in root.iter()
        if "system-bracket" in node.attrib.get("class", "").split()
    )
    assert bracket.attrib["fill"] == "#171717"
    assert bracket.attrib["d"].endswith("Z")


def test_row_end_omits_barline_segment_for_unused_voice() -> None:
    def note(voice: str) -> Event:
        return Event(
            "note", Fraction(4), [JianpuPitch(3)], start=Fraction(0), voice=voice
        )

    score = JianpuScore(
        measures=[
            Measure("1", events=[note("1"), note("2"), note("3")]),
            Measure("2", events=[note("1"), note("3")], new_system=True),
        ]
    )
    root = _root(render_score_svg(score))
    terminal = [
        node
        for node in root.iter()
        if "terminal-barline" in node.attrib.get("class", "")
    ]
    assert len(terminal) == 4
    assert len({(node.get("y1"), node.get("y2")) for node in terminal}) == 2
