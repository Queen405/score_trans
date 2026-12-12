from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.services.render import (
    PublicationRenderService,
    RenderOptions,
)
from score_trans.services.render.engraving.fonts import (
    font_registry,
)
from score_trans.services.render.engraving.renderer import (
    PublicationRenderer,  # noqa: E402
)
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_jianpu_svg,
    render_score_svg,
    render_scores_a4_pages,
    render_scores_page_svg,
)

from tests.fixtures.render_helpers import (
    _ending_nodes,
    _root,
)


def test_ending_house_bracket_spans_measures_with_hooks() -> None:
    root = _root(
        render_jianpu_svg(
            "1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 | 2 3 4 5 :| {2.} 7 1' 2' 1' |",
            RenderOptions(width=1040),
        )
    )

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")
    labels = [
        node.attrib.get("aria-label")
        for node in _ending_nodes(root, "annotation")
        if (node.attrib.get("aria-label") or "").endswith(".")
    ]
    # 两栋房子各一条横线 + 一对竖钩；编号按印刷样式显示为 1. / 2.
    assert len(lines) == 2
    assert len(hooks) == 4
    assert labels == ["1.", "2."]
    # 1 房子跨两个小节，横线必须明显长过 2 房子（一个小节）
    house1 = float(lines[0].attrib["x2"]) - float(lines[0].attrib["x1"])
    house2 = float(lines[1].attrib["x2"]) - float(lines[1].attrib["x1"])
    assert house1 > house2 * 1.5


def test_ending_house_continues_across_systems() -> None:
    score = parse_jianpu_score(
        "1=C\n4/4\n{1.} 1 2 3 4 | 2 3 4 5 | 3 4 5 6 | {.} 4 5 6 7 |"
    )
    score.measures[1].new_system = True
    root = _root(render_score_svg(score))

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")
    labels = [
        node.attrib.get("aria-label")
        for node in _ending_nodes(root, "annotation")
        if (node.attrib.get("aria-label") or "").endswith(".")
    ]
    # 跨系统截断续接：两条横线、编号在新系统重标；
    # 前一段只有左钩（系统边界开口），第二段达到两小节上限时也保持开口。
    assert len(lines) == 2
    assert labels == ["1.", "1."]
    assert len(hooks) == 1


def test_ending_house_discontinue_has_no_right_hook() -> None:
    score = parse_jianpu_score("1=C\n4/4\n{1.} 1 2 3 4 | 2 3 4 5 |")
    # MusicXML discontinue：开口结束（文本写不出的情形，直接构造模型）
    score.measures[1].ending_stop = None
    score.measures[1].ending_discontinue = "1"
    root = _root(render_score_svg(score))

    lines = _ending_nodes(root, "ending-line")
    hooks = _ending_nodes(root, "ending-hook")

    assert len(lines) == 1
    assert len(hooks) == 1


@pytest.mark.parametrize("unclosed", [False, True])
def test_ending_house_bracket_is_limited_to_two_measures(unclosed: bool) -> None:
    actual = parse_jianpu_score("1=C\n4/4\n1 | 2 | {1.} 3 | 4 | 5 |")
    expected = parse_jianpu_score("1=C\n4/4\n1 | 2 | {1.} 3 | 4 | 5 |")
    expected.measures[3].ending_stop = "1"
    expected.measures[-1].ending_stop = None
    if unclosed:
        # MusicXML 可能只有 ending start；不能因为缺少 stop 就延伸到谱尾。
        actual.measures[-1].ending_stop = None

    actual_root = _root(render_score_svg(actual))
    expected_root = _root(render_score_svg(expected))
    actual_line = _ending_nodes(actual_root, "ending-line")[0]
    expected_line = _ending_nodes(expected_root, "ending-line")[0]

    assert actual_line.attrib["x1"] == expected_line.attrib["x1"]
    assert actual_line.attrib["x2"] == expected_line.attrib["x2"]
    # 截断处表示房子仍延续，只画左钩，不能在第二小节末尾收右钩。
    assert len(_ending_nodes(actual_root, "ending-hook")) == 1
    assert len(_ending_nodes(expected_root, "ending-hook")) == 2


def test_unknown_musicxml_mark_uses_text_fallback() -> None:
    event = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(1)],
        technical=["future-technique"],
    )
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[event])])

    assert "future-technique" in render_score_svg(score)


def test_generated_full_measure_rest_is_expanded_visually() -> None:
    rest = Event(kind="rest", duration=Fraction(4), generated=True)
    score = JianpuScore(measures=[Measure("1", duration=Fraction(4), events=[rest])])
    svg = render_score_svg(score)

    assert svg.count('aria-label="0"') == 4


def test_a4_pages_are_deterministic_and_report_source_ranges() -> None:
    first = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1' |")
    second = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    for measure in first.measures:
        measure.source_page_index = 0
    for measure in second.measures:
        measure.source_page_index = 1
    pages1 = render_scores_a4_pages([first, second])
    pages2 = render_scores_a4_pages([first, second])

    assert [hashlib.sha256(page.svg.encode()).hexdigest() for page in pages1] == [
        hashlib.sha256(page.svg.encode()).hexdigest() for page in pages2
    ]
    assert pages1[0].measure_ranges[0].source_page_index == 0
    assert {item.source_page_index for item in pages1[0].measure_ranges} == {0, 1}


def test_manual_system_and_page_breaks_are_honored() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 1 2 3 4 |")
    score.measures[1].new_system = True
    score.measures[2].new_page = True

    pages = render_scores_a4_pages([score])

    assert len(pages) >= 2


def test_slur_continues_across_system_break() -> None:
    score = parse_jianpu_score("1=C\n4/4\n(1 2 | 3 4) |")
    score.measures[1].new_system = True
    root = _root(render_scores_a4_pages([score])[0].svg)
    slurs = [node for node in root.iter() if node.attrib.get("class") == "slur"]

    assert len(slurs) == 2
    assert {node.attrib.get("data-continuation") for node in slurs} == {"end", "start"}


def test_multi_part_system_contains_all_parts_and_aligned_bars() -> None:
    high = parse_jianpu_score("1=C\n4/4\n1 2 | 3 4 |")
    low = parse_jianpu_score("1=C\n4/4\n5 6 | 7 1 |")
    high.part_index, high.part_count, high.part_name = 0, 2, "高声部"
    low.part_index, low.part_count, low.part_name = 1, 2, "低声部"

    pages = render_scores_a4_pages([high, low])

    assert len(pages) == 1
    assert "高声部" in pages[0].svg
    assert "低声部" in pages[0].svg
    # The middle barline is drawn separately on each single-line staff.
    assert pages[0].svg.count('class="measure"') == 2


def test_page_number_offset_is_applied_to_rendered_pages() -> None:
    score = parse_jianpu_score("1=C\n4/4\n" + " 1 |" * 20)
    score.measures[5].new_page = True
    pages = PublicationRenderer(PublicationStyle(page_height=500.0)).render_scores(
        [score], page_index_offset=3
    )

    assert len(pages) > 1
    assert 'class="annotation page-number"' in pages[0].svg
    assert ">4</text>" in pages[0].svg
    assert ">5</text>" in pages[1].svg


def test_custom_page_size_is_preserved() -> None:
    svg = render_scores_page_svg(
        [parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")],
        page_width=600,
        page_height=800,
    )
    root = _root(svg)

    assert root.attrib["width"] == "600"
    assert root.attrib["height"] == "800"


def test_measure_number_modes() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 | 2 | 3 | 4 | 5 | 6 |")

    all_svg = render_score_svg(score, RenderOptions(measure_number_mode="all"))
    none_svg = render_score_svg(
        score,
        RenderOptions(measure_number_mode="none"),
    )
    row_svg = render_score_svg(score, RenderOptions(measure_number_mode="row_start"))

    assert all_svg.count('class="measure-no"') == 6
    assert 'class="measure-no"' not in none_svg
    assert 0 < row_svg.count('class="measure-no"') < 6


def test_service_writes_scene_render_map(tmp_path: Path) -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 |")
    score.measures[0].events[0].source_ids = ["s1:i10"]
    pages = PublicationRenderService().render_scores_a4_svg_pages(
        [score], tmp_path / "score.svg"
    )

    assert pages[0].path.exists()
    assert pages[0].render_map_path is not None
    payload = json.loads(pages[0].render_map_path.read_text(encoding="utf-8"))
    assert payload["anchors"][0]["selector"] == 'g[data-source-ids~="s1:i10"]'


def test_bundled_font_manifest_is_stable() -> None:
    registry = font_registry()

    assert len(registry.manifest_hash) == 64
    assert registry.measure("简谱 123", 20) > 0


def test_bundled_font_ink_bounds_are_deterministic() -> None:
    registry = font_registry()
    first = registry.ink_bounds("♯1●", 20)
    second = registry.ink_bounds("♯1●", 20)

    assert first == second
    assert first[0] < first[2]
    assert first[1] < first[3]


def test_ink_bounds_advances_cursor_for_multi_char_text() -> None:
    """ink_bounds must advance the cursor per character, so multi-char text
    width approximates advance (within side-bearing tolerance).  A regression
    where ``cursor_em`` only advanced on the error path made every multi-char
    bbox as narrow as the widest single glyph."""
    registry = font_registry()
    for text in ["Twinkle", "春天到了", "mf"]:
        ink = registry.ink_bounds(text, 18)
        advance = registry.measure(text, 18)
        ink_width = ink[2] - ink[0]
        assert abs(ink_width - advance) < 6.0, (
            f"{text!r}: ink_width={ink_width:.2f} vs advance={advance:.2f}"
        )


def test_a4_viewbox_is_stable() -> None:
    svg = render_scores_a4_pages([parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")])[0].svg
    root = _root(svg)

    assert root.attrib["width"] == "1240"
    assert root.attrib["height"] == "1754"
    assert root.attrib["viewBox"] == "0 0 1240 1754"


def test_saved_page_respects_start_number_and_matches_preview(tmp_path: Path) -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 |")
    service = PublicationRenderService()
    for mode, count in (("all", 2), ("row_start", 1), ("none", 0)):
        preview = service.build_scores_a4_publication_pages(
            [score], measure_number_mode=mode, initial_measure_number=31
        )
        saved = service.render_scores_a4_svg_pages(
            [score],
            tmp_path / f"{mode}.svg",
            measure_number_mode=mode,
            initial_measure_number=31,
        )
        assert saved[0].path.read_text(encoding="utf8") == preview[0].svg
        assert preview[0].svg.count('class="measure-no"') == count
        assert [box.measure_number for box in saved[0].measure_boxes] == [31, 32]
