from __future__ import annotations

import re
from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.common.errors import RenderError
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
)
from score_trans.services.render.engraving.incremental import RenderPlanCache
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
)

from tests.fixtures.render_helpers import (
    _bbox,
    _root,
    _text_box,
    _translate,
)


def test_chord_accidentals_keep_their_pitch_source_ids_after_pitch_sorting() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(
                1,
                accidental=Fraction(-1),
                source_id="note-low",
                accidental_source_id="accidental-low",
            ),
            JianpuPitch(
                6,
                accidental=Fraction(1),
                source_id="note-high",
                accidental_source_id="accidental-high",
            ),
        ],
        source_roles={
            "note": ["note-low", "note-high"],
            "accidental": ["accidental-low", "accidental-high"],
        },
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    root = _root(render_score_svg(score))
    accidentals = {
        node.attrib["aria-label"]: node.attrib["data-source-ids"]
        for node in root.iter()
        if node.attrib.get("class") == "accidental"
    }

    assert accidentals == {"♭": "accidental-low", "♯": "accidental-high"}


def test_event_dynamic_is_not_rendered_again_as_measure_text() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        dynamic="f",
    )
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[event],
        text_blocks=[TextBlock("f", role="expression")],
    )

    svg = render_score_svg(JianpuScore(measures=[measure]))

    assert svg.count('class="dynamic"') == 1


def test_dynamic_mark_clears_low_octave_chord_attachments() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[
            JianpuPitch(2),
            JianpuPitch(5),
            JianpuPitch(2, octave=-1),
            JianpuPitch(5, octave=-1),
        ],
        dynamic="f",
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    dynamic = next(
        node for node in root.iter() if node.attrib.get("class") == "dynamic"
    )
    dynamic_box = _bbox(dynamic)
    lowest_octave_dot_bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    )

    assert (
        dynamic_box[1] - lowest_octave_dot_bottom
        >= PublicationStyle().dynamic_clearance - 0.1
    )


def test_dynamic_uses_engraved_glyph_and_clears_digit_ink() -> None:
    score = parse_jianpu_score("4/4\n\\p 1 \\f 2 \\pp 3 \\ff 4 |")
    renderer = PublicationRenderer(PublicationStyle())
    cache = RenderPlanCache()
    page = renderer.render_scores([score], out_cache=cache)[0]
    cache.page_svgs.clear()
    assert renderer.render_scores([score], plan_cache=cache)[0].svg == page.svg
    root = _root(page.svg)
    for mark, expected in zip(
        (node for node in root.iter() if node.get("class") == "dynamic"),
        ("p", "f", "pp", "ff"),
        strict=True,
    ):
        assert mark.get("aria-label") == expected
        assert mark.get("data-font-face") == "music"
        assert len(mark.findall("svg:path", {"svg": "http://www.w3.org/2000/svg"})) == 1
        assert mark.findtext("{http://www.w3.org/2000/svg}text") == expected
        parent = next(node for node in root.iter() if mark in list(node))
        note = next(node for node in parent if node.get("class") == "note")
        left, top, width, _height = _bbox(mark)
        _note_left, note_top, _note_width, note_height = _bbox(note)
        assert top - note_top - note_height == pytest.approx(
            PublicationStyle().dynamic_digit_clearance, abs=0.1
        )
        assert left + width / 2 == pytest.approx(_translate(note)[0], abs=0.1)


def test_tie_clears_wide_dynamic_at_its_start() -> None:
    root = _root(render_jianpu_svg("4/4\n\\fff q1~ ~q1 2 3 4 |"))
    mark = next(node for node in root.iter() if node.get("class") == "dynamic")
    tie = next(node for node in root.iter() if node.get("class") == "tie")
    _left, top, _width, _height = _bbox(mark)
    _, tie_top, _, tie_height = _bbox(tie)
    assert tie_top + tie_height < top


@pytest.mark.parametrize(
    ("token", "mark_id"),
    [
        ("^>", "accent"),
        ("^bz", "marcato"),
        ("^f", "fermata"),
        ("^r", "trill-mark"),
        ("^t", "turn"),
        ("^.", "staccato"),
        ("^-", "tenuto"),
    ],
)
@pytest.mark.parametrize("at_start", [True, False])
def test_slur_separates_inside_and_outside_endpoint_marks(
    token: str, mark_id: str, at_start: bool
) -> None:
    body = f"{token} (3 4) |" if at_start else f"(3 {token} 4) |"
    root = _root(render_jianpu_svg(f"1=C\n2/4\n{body}"))
    arc = next(node for node in root.iter() if node.get("class") == "slur")
    mark = next(
        node
        for node in root.iter()
        if node.get("data-mark") == mark_id
        and "performance-mark" in node.get("class", "").split()
    )
    x1, y1, _, _, _, _, x2, y2, *_ = [
        float(value) for value in re.findall(r"[-\d.]+", arc.attrib["d"])
    ]
    mark_x, mark_y, mark_w, mark_h = _bbox(mark)
    endpoint_x, endpoint_y = (x1, y1) if at_start else (x2, y2)
    assert mark_x <= endpoint_x <= mark_x + mark_w
    if mark_id == "tenuto":
        assert endpoint_y < mark_y
    else:
        assert y1 == pytest.approx(y2, abs=0.6)
        assert mark_y + mark_h < _bbox(arc)[1]


def test_dynamic_stays_next_to_beamed_note_in_upper_voice() -> None:
    score = parse_jianpu_score("4/4\n\\p q1 q2 3 4 5 & w6, |")
    root = _root(render_score_svg(score))
    mark = next(node for node in root.iter() if node.get("class") == "dynamic")
    parent = next(node for node in root.iter() if mark in list(node))
    note = next(node for node in parent if node.get("class") == "note")
    note_x = _translate(note)[0]
    beam = next(
        node
        for node in root.iter()
        if "beam-line" in node.get("class", "").split()
        and float(node.get("x1", 0)) <= note_x <= float(node.get("x2", 0))
    )
    beam_bottom = float(beam.attrib["y1"]) + float(beam.attrib["stroke-width"]) / 2
    mark_top = _bbox(mark)[1]
    assert mark_top - beam_bottom == pytest.approx(
        PublicationStyle().dynamic_clearance, abs=0.15
    )


def test_dynamic_stays_close_when_lower_lane_is_empty_in_its_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\nw1 & w6, | q[2,+6,,] s0 s0 0 h0 |")
    score.measures[1].events[0].dynamic = "p"
    root = _root(render_score_svg(score))
    measure = next(
        node for node in root.iter() if node.get("data-measure-key") == "0:1"
    )
    dynamic = next(node for node in measure.iter() if node.get("class") == "dynamic")
    event = next(
        node for node in measure.iter() if node.get("data-note-token") == "q[2,+6,,]"
    )
    bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in event.iter()
        if node.get("class") == "octave-dot"
    )
    assert _bbox(dynamic)[1] - bottom == pytest.approx(
        PublicationStyle().dynamic_clearance, abs=0.1
    )


def test_event_lyric_clears_low_octave_chord_attachments() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(2), JianpuPitch(5), JianpuPitch(2, octave=-1)],
        lyric="春",
    )
    root = _root(render_score_svg(JianpuScore(measures=[Measure("1", events=[event])])))
    lyric = next(node for node in root.iter() if node.attrib.get("class") == "lyric")
    lyric_box = _text_box(lyric)
    lowest_octave_dot_bottom = max(
        float(node.attrib["cy"]) + float(node.attrib["r"])
        for node in root.iter()
        if node.attrib.get("class") == "octave-dot"
    )

    assert lyric_box[1] >= lowest_octave_dot_bottom + 6


def test_event_lyric_is_not_rendered_again_from_measure_text_block() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(3)],
        lyric="春",
    )
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=[event],
        text_blocks=[TextBlock("春", role="lyric", start=Fraction(0))],
    )

    root = _root(render_score_svg(JianpuScore(measures=[measure])))

    assert (
        sum(
            1
            for node in root.iter()
            if node.attrib.get("class") == "lyric"
            and node.attrib.get("aria-label") == "春"
        )
        == 1
    )


def test_timed_lyrics_are_not_duplicated_by_event_lyrics() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |\n/L: q就 q老 q师 q老 q师/")

    root = _root(render_score_svg(score))
    lyrics = [node for node in root.iter() if node.attrib.get("class") == "lyric"]

    assert [node.attrib["aria-label"] for node in lyrics] == [
        "就",
        "老",
        "师",
        "老",
        "师",
    ]


def test_oversized_lyric_reports_measure_instead_of_rendering_overflow() -> None:
    event = Event("note", Fraction(1), [JianpuPitch(3)], lyric="超长歌词" * 100)
    measure = Measure("1", duration=Fraction(4), events=[event])
    with pytest.raises(RenderError, match="第 1 小节.*超出页面"):
        PublicationRenderer(
            PublicationStyle(page_width=400, margin_left=40, margin_right=40)
        ).render_scores([JianpuScore(measures=[measure])])


def test_spanners_tuplets_marks_and_lyrics_are_rendered() -> None:
    score = parse_jianpu_score("1=C\n4/4\n$^.1 2 3$ 4~ | ~4 (5 6) |\n/L: 春 江 花 月/")
    score.measures[0].events[0].dynamic = "mf"
    score.measures[0].repeat_start = True
    score.measures[1].repeat_end = True
    score.measures[1].ending_start = "1"
    svg = render_score_svg(score)

    assert 'class="tuplet-bracket"' in svg
    assert 'class="tuplet-number"' in svg
    assert 'class="tie"' in svg
    assert 'class="slur"' in svg
    assert 'data-mark="staccato"' in svg
    assert 'class="dynamic"' in svg
    assert 'class="lyric"' in svg
    assert 'class="repeat-dot"' in svg
    assert 'class="ending-line"' in svg


def test_measure_repeat_count_is_rendered() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 *3 |"))

    repeat_counts = [
        node.attrib.get("aria-label")
        for node in root.iter()
        if node.attrib.get("class") == "repeat-count"
    ]

    assert repeat_counts == ["*3"]


def test_measure_repeat_count_after_barline_is_rendered() -> None:
    root = _root(render_jianpu_svg("1=C\n4/4\n1 2 3 4 | *2"))

    repeat_counts = [
        node.attrib.get("aria-label")
        for node in root.iter()
        if node.attrib.get("class") == "repeat-count"
    ]

    assert repeat_counts == ["*2"]


def test_jasmine_marcato_keeps_paired_slurs_identical() -> None:
    root = _root(
        render_jianpu_svg(r"2/4 \pp ^bz (s5' s6') ^. s5' s3' (s5' s6') ^. s5' s3' |")
    )
    first, second = [_bbox(n) for n in root.iter() if n.get("class") == "slur"]
    mark = next(
        n
        for n in root.iter()
        if n.get("data-mark") == "marcato"
        and "performance-mark" in n.get("class", "").split()
    )
    assert first[1:] == pytest.approx(second[1:], abs=0.1)
    assert _bbox(mark)[1] + _bbox(mark)[3] < first[1]


def test_tie_is_inside_slur_with_shared_endpoints() -> None:
    root = _root(render_jianpu_svg("2/4 (5~ ~5) |"))
    arc = next(_bbox(n) for n in root.iter() if n.get("class") == "slur")
    tie = next(_bbox(n) for n in root.iter() if n.get("class") == "tie")
    assert arc[1] + arc[3] < tie[1]


@pytest.mark.parametrize("body", ["^. (sn4 s7)", "(s7 ^. sn4)", "^- (sn4 s7)"])
def test_gobi_short_slur_levels_with_articulation(body: str) -> None:
    root = _root(render_jianpu_svg(f"2/4 {body} q0 0 |"))
    arc = next(n for n in root.iter() if n.get("class") == "slur")
    mark = next(
        n for n in root.iter() if "performance-mark" in n.get("class", "").split()
    )
    fields = arc.attrib["d"].split()
    assert float(fields[2]) == pytest.approx(float(fields[9]))
    if mark.get("data-mark") == "staccato":
        assert _bbox(mark)[1] + _bbox(mark)[3] < _bbox(arc)[1]
    else:
        assert float(fields[2]) < _bbox(mark)[1]


def test_staccato_above_middle_of_slur() -> None:
    root = _root(render_jianpu_svg("4/4 (1 ^. 2 3 4) |"))
    arc = next(n for n in root.iter() if n.get("class") == "slur")
    mark = next(n for n in root.iter() if "staccato" in n.get("class", "").split())
    assert _bbox(mark)[1] + _bbox(mark)[3] < _bbox(arc)[1]
