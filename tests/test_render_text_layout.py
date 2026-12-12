from __future__ import annotations

from fractions import Fraction

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.models.score import (
    Event,
    JianpuPitch,
    Measure,
    TextBlock,
)
from score_trans.services.render import (
    A4LayoutOptions,
    RenderOptions,
)
from score_trans.services.render.engraving.layout_types import (  # noqa: E402
    _Cell,
)
from score_trans.services.render.engraving.line_breaks import (  # noqa: E402
    _fixed_system_plan,
)
from score_trans.services.render.engraving.measure_text import (  # noqa: E402
    _measure_text_layout,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_score_svg,
    render_scores_a4_pages,
)

from tests.fixtures.render_helpers import (
    _bbox,
    _ending_nodes,
    _root,
    _scale,
    _translate,
)


def _assert_rendered_lyrics_align_with_notes(svg: str) -> None:
    """逐字断言：渲染结果中每个歌词与同一行声部中 x 最近的音符对齐（< 1px）。"""
    root = _root(svg)
    notes = [
        _translate(node) for node in root.iter() if node.attrib.get("class") == "note"
    ]
    content = next(
        node for node in root if node.attrib.get("class") == "publication-content"
    )
    content_scale = _scale(content)
    lyrics = [
        (
            (
                (
                    float(node.attrib["data-bbox"].split()[0])
                    + float(node.attrib["data-bbox"].split()[2]) / 2
                )
                / content_scale,
                _translate(node)[1],
            ),
            node.attrib.get("aria-label"),
        )
        for node in root.iter()
        if node.attrib.get("class") == "lyric"
    ]
    assert lyrics
    for (lyric_x, lyric_y), text in lyrics:
        above = [(nx, ny) for nx, ny in notes if ny < lyric_y - 5]
        assert above, f"歌词 {text} 下方找不到音符行"
        staff_y = max(ny for _, ny in above)
        row = [nx for nx, ny in above if abs(ny - staff_y) < 2]
        note_x = min(row, key=lambda value: abs(value - lyric_x))
        assert abs(lyric_x - note_x) < 1.0, (
            f"歌词 {text}: x={lyric_x:.1f}, 最近音符 x={note_x:.1f}"
        )


def test_lyrics_align_with_notes_in_multi_part_render() -> None:
    parts = parse_jianpu_parts(
        "1=C\n4/4\n"
        '// @part 1 name="a"\n'
        "1 2 3 4 | 5 6 7 1 |\n"
        '// @part 2 name="b"\n'
        "1 2 3 4 | 5 6 7 1 |\n"
        "/L: 春 眠 觉 晓 | 夜 来 风 雨/"
    )

    pages = render_scores_a4_pages([part.score for part in parts])

    _assert_rendered_lyrics_align_with_notes(pages[0].svg)


def test_lyrics_align_with_notes_in_mixed_duration_measure() -> None:
    score = parse_jianpu_score("1=C\n4/4\nh1 2 3 | w5 |\n/L: h春 眠 觉 | 夜/")

    pages = render_scores_a4_pages([score])

    _assert_rendered_lyrics_align_with_notes(pages[0].svg)


def test_measure_text_layout_interpolates_between_event_positions() -> None:
    events = [
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(1)],
            start=Fraction(0),
        ),
        Event(
            kind="note",
            duration=Fraction(1),
            pitches=[JianpuPitch(2)],
            start=Fraction(2),
        ),
    ]
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=events,
        text_blocks=[
            TextBlock("中", role="expression", start=Fraction(1)),
            TextBlock("尾", role="expression", start=Fraction(3)),
        ],
    )
    style = PublicationStyle()
    event_spans = [(Fraction(0), Fraction(1), 100.0), (Fraction(2), Fraction(3), 300.0)]

    layouts = _measure_text_layout(
        measure, 0.0, 440.0, 0.0, style, event_spans=event_spans
    )

    by_text = {layout.text: layout for layout in layouts}
    middle = by_text["中"].bbox.x + by_text["中"].bbox.width / 2
    tail = by_text["尾"].bbox.x + by_text["尾"].bbox.width / 2
    # start=1 在 0/2 两事件中点 -> x=200；start=3 越过末事件 -> 钳制到 300
    assert abs(middle - 200.0) < 1.0
    assert abs(tail - 300.0) < 1.0


def test_ending_continuation_label_clears_previous_system_lyrics() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n{1,2.} 1 2 3 4 | 2 3 4 5 | 3 4 5 6 | {.} 4 5 6 7 |\n"
        "/L: 四 二 三 四 | 五 六 七 八 | 九 十 十 一 | 十 二 十 三 四/"
    )
    score.measures[1].new_system = True
    root = _root(
        render_score_svg(
            score,
            RenderOptions(
                title="",
                width=800,
                margin=24,
                show_measure_numbers=True,
                show_title=False,
                show_page_number=False,
            ),
        )
    )

    continuation = next(
        node
        for node in _ending_nodes(root, "annotation")
        if node.attrib.get("data-ending-resumed") == "1"
    )
    label_x, label_y, _label_width, _label_height = _bbox(continuation)
    previous_lyric_bottoms = []
    for lyric in _ending_nodes(root, "lyric"):
        _x, y, _width, height = _bbox(lyric)
        if y + height < label_y:
            previous_lyric_bottoms.append(y + height)
    assert previous_lyric_bottoms
    assert label_y - max(previous_lyric_bottoms) >= 6
    assert label_x >= 0
    for node in _ending_nodes(root, "ending-line") + _ending_nodes(root, "ending-hook"):
        assert len(node.attrib["data-bbox"].split()) == 4
        assert node.attrib["data-ending-number"] == "1,2"


def test_ending_layout_reserves_space_for_every_part() -> None:
    lead = parse_jianpu_score("1=C\n4/4\n|: 1 | {1.} 2 | 3 :| {2.} 4 |")
    bass = parse_jianpu_score("1=C\n4/4\n|: 5, | {1.} 6, | 7, :| {2.} 1 |")

    lead.part_count = 2
    bass.part_count = 2
    bass.part_index = 1
    pages = PublicationRenderer().render_scores(
        [lead, bass], fit_content_height=True, show_title=False
    )

    assert len(pages) == 1
    root = _root(pages[0].svg)
    assert len(_ending_nodes(root, "ending-line")) == 4
    assert len(_ending_nodes(root, "ending-hook")) == 8
    assert (
        len(
            [
                node
                for node in _ending_nodes(root, "annotation")
                if node.attrib.get("data-ending-number")
            ]
        )
        == 4
    )


def test_fixed_measures_per_system_keeps_full_rows_and_natural_short_row() -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + "\n".join(["q1 q2 q3 q4 |"] * 10))

    page = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(measures_per_system=4)
    )[0]
    root = _root(page.svg)
    rows: dict[float, list[float]] = {}
    for node in root.iter():
        if node.attrib.get("class") != "measure":
            continue
        y = float(node.attrib["y1"])
        rows.setdefault(y, []).append(float(node.attrib["x1"]))

    ordered = [rows[y] for y in sorted(rows)]
    assert len(ordered) == 3
    assert ordered[1] == pytest.approx(ordered[0])
    assert len(ordered[2]) == 1
    assert ordered[2][0] == pytest.approx(ordered[0][0])


def test_fixed_five_fits_feasible_rows_even_when_the_shared_columns_do_not() -> None:
    style = PublicationStyle(measures_per_system=5)
    fractions = [0.38, 0.14, 0.14, 0.14, 0.14, 0.14, 0.38, 0.14, 0.14, 0.14, 0.14]
    cells = [
        _Cell(index, [], fraction * style.content_width, forced_page=index == 10)
        for index, fraction in enumerate(fractions)
    ]

    rows = _fixed_system_plan(cells, style, 5)

    assert [end for end, _ in rows] == [5, 10, 11]
    assert rows[-1][1] == pytest.approx([style.content_width / 5])
    for start, (end, widths) in zip((0, 5), rows[:2], strict=True):
        assert sum(widths) == pytest.approx(style.content_width)
        assert all(
            width >= cell.width
            for cell, width in zip(cells[start:end], widths, strict=True)
        )


def test_a4_layout_options_validate_measures_per_system() -> None:
    for value in (0, 3, 4, 5, 6, 7, 8):
        assert A4LayoutOptions(measures_per_system=value).measures_per_system == value
    for value in (1, 2, 9, "4", True):
        with pytest.raises(ValueError):
            A4LayoutOptions(measures_per_system=value)


def test_gap_lyrics_participate_in_horizontal_width_and_never_overflow() -> None:
    text = (
        "1=C\n4/4\n"
        + "\n".join(["0 0 0 0 |"] * 12)
        + "\n/L: "
        + " | ".join(
            ["averylonglyric averylonglyric averylonglyric averylonglyric"] * 12
        )
        + "/"
    )
    score = parse_jianpu_score(text)
    assert (
        sum(bool(event.lyric) for measure in score.measures for event in measure.events)
        == 0
    )
    assert sum(len(measure.text_blocks) for measure in score.measures) == 48

    pages = PublicationRenderer().render_scores([score])

    assert not any(
        issue["kind"] in {"page-overflow", "measure-overflow"}
        for page in pages
        for issue in page.scene.geometry_issues
    )


def test_gap_lyrics_expand_dense_measures_instead_of_failing() -> None:
    text = (
        "1=C\n4/4\n"
        + "\n".join(["0 0 0 0 |"] * 4)
        + "\n/L: "
        + " | ".join(
            ["averylonglyric averylonglyric averylonglyric averylonglyric"] * 4
        )
        + "/"
    )
    score = parse_jianpu_score(text)

    pages = PublicationRenderer(PublicationStyle(measures_per_system=4)).render_scores(
        [score]
    )

    assert len(pages) == 1
    assert not any(
        issue["kind"] in {"page-overflow", "measure-overflow"}
        for page in pages
        for issue in page.scene.geometry_issues
    )
