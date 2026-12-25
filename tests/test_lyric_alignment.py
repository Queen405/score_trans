from __future__ import annotations

from collections import defaultdict
from fractions import Fraction

import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.models.score import (
    Event,
    JianpuPitch,
    Measure,
    RangeSegment,
    TextBlock,
)
from score_trans.services.render.engraving.fonts import font_registry
from score_trans.services.render.engraving.measure_text import _measure_text_layout
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.options import A4LayoutOptions, RenderOptions
from score_trans.services.render.publication_style import _a4_renderer

_KANGDING_BODY = (
    "1=C\n"
    "2/4\n"
    "q3 q5 q6 s6 s5 | (q6. s3) 2 | q3 q5 q6 s6 s5 | q6 q5 3 |\n"
    "q3 q5 q6 s6 s5 | (q6. s3) 2 | q3 q5 q6 s6 s5 | q6 q5 3 |\n"
    "q3 q5 q6 s6 s5 | (q6. s3) 2 | q3 q5 q6 s6 s5 | q6 q5 3 |\n"
)
_BAR_V1 = [
    "q{跑} q{马} q{（溜} s{溜} s{的）}",
    "山 上",
    "q{一} q{朵} q{（溜} s{溜} s{的）}",
    "q{云} q{哟，} 0",
]
_BAR_V2 = [
    "q{李} q{家} q{（溜} s{溜} s{的）}",
    "大 姐",
    "q{人} q{才} q{（溜} s{溜} s{的）}",
    "q{好} q{哟，} 0",
]
_BAR_V3 = [
    "q{一} q{来} q{（溜} s{溜} s{的）}",
    "看 上",
    "q{人} q{才} q{（溜} s{溜} s{的）}",
    "q{好} q{哟，} 0",
]
_BAR_V4 = [
    "q{世} q{间} q{（溜} s{溜} s{的）}",
    "女 子",
    "q{任} q{我} q{（溜} s{溜} s{的）}",
    "q{爱} q{哟，} 0",
]


def _lyric_source(measure_count: int) -> str:
    patterns = (_BAR_V1, _BAR_V2, _BAR_V3, _BAR_V4)
    one_bar_lines = [
        "q3 q5 q6 s6 s5 |",
        "(q6. s3) 2 |",
        "q3 q5 q6 s6 s5 |",
        "q6 q5 3 |",
    ]
    mel = " ".join(one_bar_lines[i % 4] for i in range(measure_count))
    cells = [
        " & ".join(patterns[v][i % 4] for v in range(4)) for i in range(measure_count)
    ]
    return f"title=多段歌词对齐回归\n1=C\n2/4\n{mel}\n/L: " + " | ".join(cells) + "/\n"


def _render_lyric_boxes(measure_count: int = 12, mps: int = 4):
    text = _lyric_source(measure_count)
    scores = [p.score for p in parse_jianpu_parts(text)]
    renderer = _a4_renderer(
        RenderOptions(title=scores[0].title), A4LayoutOptions(measures_per_system=mps)
    )
    pages = renderer.render_scores(
        scores, title=scores[0].title, initial_measure_number=1
    )
    reg = font_registry()
    per_page = []
    for page in pages:
        # Map each lyric node to its measure's staff (mb.y, part_index) via nearest measure box
        boxes = []
        for node in page.scene.nodes:
            if str(node.attrs.get("class", "")) != "lyric":
                continue
            txt = node.glyph_text or node.text or ""
            size = float(node.attrs["font-size"])
            xa, yb = float(node.attrs["x"]), float(node.attrs["y"])
            il, it, ir, ib = reg.ink_bounds(txt, size, 500)
            cx = xa + (il + ir) / 2
            # find nearest measure box containing this lyric horizontally & vertically close
            cand = [
                mb
                for mb in page.scene.measure_boxes
                if mb.x - 5 <= cx <= mb.x + mb.width + 5
                and mb.y - 40 <= yb - it <= mb.y + mb.height + 60
            ]
            assert cand, f"no measure box for lyric {txt} at ({cx}, {yb})"
            mb = min(cand, key=lambda m: abs((m.y + m.height / 2) - yb))
            boxes.append(
                {
                    "mb_y": mb.y,
                    "mb_index": mb.index,
                    "part_index": mb.part_index,
                    "text": txt,
                    "base": yb,
                    "l": xa + il,
                    "r": xa + ir,
                    "top": yb + it,
                    "bot": yb + ib,
                }
            )
        per_page.append((page, boxes))
    return per_page


def _verse_rows_for_row(boxes: list[dict]) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for b in sorted(boxes, key=lambda z: z["base"]):
        if rows and b["base"] - rows[-1][-1]["base"] < 11.0:
            rows[-1].append(b)
        else:
            rows.append([b])
    rows.sort(key=lambda r: sum(x["base"] for x in r) / len(r))
    return rows


def test_multi_verse_baselines_stay_level_across_measures_fixed_grid() -> None:
    per_page = _render_lyric_boxes(measure_count=4, mps=4)
    assert len(per_page) == 1
    _, boxes = per_page[0]
    rows = _verse_rows_for_row(boxes)
    assert len(rows) == 4
    for vi, row in enumerate(rows):
        bases = [item["base"] for item in row]
        assert max(bases) - min(bases) == pytest.approx(0.0, abs=1e-6), (
            f"verse {vi + 1} baselines are not level across measures: "
            f"{[round(b, 2) for b in bases]}"
        )


def test_multi_verse_min_clearance_does_not_collapse_on_punctuation() -> None:
    per_page = _render_lyric_boxes(measure_count=4, mps=4)
    _, boxes = per_page[0]
    rows = _verse_rows_for_row(boxes)
    min_gap = float("inf")
    for prev_row, next_row in zip(rows, rows[1:]):
        for a in prev_row:
            for b in next_row:
                if b["r"] >= a["l"] - 2.0 and a["r"] >= b["l"] - 2.0:
                    min_gap = min(min_gap, b["top"] - a["bot"])
    assert min_gap != float("inf"), "no overlapping lyric pair was measured"
    # Default A4 style lyric_verse_clearance = 13.0 * 0.9 = 11.7 units.
    assert min_gap >= 11.69, f"adjacent verse ink gap collapsed to {min_gap:.3f} units"


@pytest.mark.parametrize("mps", [0, 4])
def test_multi_verse_alignment_holds_under_fixed_and_auto_line_breaks(mps: int) -> None:
    per_page = _render_lyric_boxes(measure_count=12, mps=mps)
    checked_rows = 0
    for page, boxes in per_page:
        # Group lyric boxes by staff row (cluster by measure_box y + part_index)
        staff_groups: dict[tuple[int, int], list[dict]] = defaultdict(list)
        for b in boxes:
            # cluster mb_y within 5 units into one row key
            found_key = next(
                (
                    k
                    for k in staff_groups
                    if k[1] == b["part_index"] and abs(k[0] - b["mb_y"]) < 5.0
                ),
                None,
            )
            key = (
                found_key
                if found_key is not None
                else (round(b["mb_y"], 1), b["part_index"])
            )
            staff_groups[key].append(b)
        for items in staff_groups.values():
            rows = _verse_rows_for_row(items)
            if len(rows) < 2:
                continue
            # Only assert on verses that appear in multiple measures on this row
            checked_rows += 1
            for vi, row in enumerate(rows):
                # Count how many distinct measures contribute to this row
                m_indices = {item["mb_index"] for item in row}
                bases = [item["base"] for item in row]
                assert max(bases) - min(bases) == pytest.approx(0.0, abs=1e-6), (
                    f"mps={mps} verse row {vi} with measures {sorted(m_indices)} "
                    f"has unlevel baselines {[round(b, 2) for b in sorted(bases)]}"
                )
        assert not any(
            issue["kind"] in {"page-overflow", "measure-overflow"}
            for issue in page.scene.geometry_issues
        )
    assert checked_rows > 0


def _render_kd_page():
    scores = [p.score for p in parse_jianpu_parts(_lyric_source(4))]
    r = _a4_renderer(
        RenderOptions(title=scores[0].title), A4LayoutOptions(measures_per_system=4)
    )
    return r.render_scores(scores, title=scores[0].title, initial_measure_number=1)[0]


def _bar1_digit_centers_and_v1_ink():
    page = _render_kd_page()
    reg = font_registry()
    mb0 = sorted(page.scene.measure_boxes, key=lambda m: m.index)[0]
    note_centers = sorted(
        rec.bbox.x + rec.bbox.width / 2
        for rec in page.scene.geometry_records
        if rec.kind == "note"
        and mb0.x - 1 <= rec.bbox.x + rec.bbox.width / 2 <= mb0.x + mb0.width + 1
    )
    lyr = []
    for n in page.scene.nodes:
        if str(n.attrs.get("class", "")) != "lyric":
            continue
        bb = [float(v) for v in str(n.attrs["data-bbox"]).split()]
        if not (mb0.x - 5 <= bb[0] <= mb0.x + mb0.width + 5):
            continue
        size = float(n.attrs["font-size"])
        txt = n.glyph_text or n.text or ""
        il, _, ir, _ = reg.ink_bounds(txt, size, 500)
        xa = float(n.attrs["x"])
        lyr.append((txt, float(n.attrs["y"]), xa + il, xa + ir, size))
    min_base = min(x[1] for x in lyr)
    v1 = sorted([x for x in lyr if abs(x[1] - min_base) < 3], key=lambda x: x[2])
    return note_centers, v1


def test_kd_bar1_core_characters_align_on_their_notes() -> None:
    note_centers, v1 = _bar1_digit_centers_and_v1_ink()
    assert len(note_centers) == 5
    # Expected syllable-to-note mapping in bar 1:
    # 跑 -> note0, 马 -> note1, （溜 core 溜 -> note2, 溜 -> note3, 的 core 的 -> note4.
    assert [x[0] for x in v1] == ["跑", "马", "（溜", "溜", "的）"]
    reg = font_registry()
    for (txt, _base, _l, _r, size), target_nx in zip(v1, note_centers, strict=True):
        if txt == "（溜":
            core = "溜"
            # Core char starts after prefix advance of '（'
            # Measure from full ink via bounds of substring position:
            # actual pen start = ink left of full string minus ink_left of full string
            full_l, _, _, _ = reg.ink_bounds(txt, size, 500)
            # Compute substring '溜' bounds relative to its own pen:
            p_adv = reg.measure("（", size, 500)
            core_l_pen, _, core_r_pen, _ = reg.ink_bounds(core, size, 500)
            pen_x = _l - full_l
            core_left = pen_x + p_adv + core_l_pen
            core_right = pen_x + p_adv + core_r_pen
            ccx = (core_left + core_right) / 2
        elif txt == "的）":
            core = "的"
            full_l, _, _, _ = reg.ink_bounds(txt, size, 500)
            core_l, _, core_r, _ = reg.ink_bounds(core, size, 500)
            pen_x = _l - full_l
            core_left = pen_x + core_l
            core_right = pen_x + core_r
            ccx = (core_left + core_right) / 2
        else:
            ccx = (_l + _r) / 2
        assert abs(ccx - target_nx) < 0.8, (
            f"{txt} core center {ccx:.2f} != note center {target_nx:.2f} (dx={ccx - target_nx:.2f})"
        )


def test_kd_note_spacings_are_not_distorted_by_parenthesis_lyrics() -> None:
    parens_centers, _ = _bar1_digit_centers_and_v1_ink()
    plain_text = _lyric_source(4).replace("q{（溜}", "q溜").replace("s{的）}", "s的")
    scores = [p.score for p in parse_jianpu_parts(plain_text)]
    page = _a4_renderer(
        RenderOptions(), A4LayoutOptions(measures_per_system=4)
    ).render_scores(scores, title=scores[0].title, initial_measure_number=1)[0]
    mb0 = sorted(page.scene.measure_boxes, key=lambda m: m.index)[0]
    plain_centers = sorted(
        rec.bbox.x + rec.bbox.width / 2
        for rec in page.scene.geometry_records
        if rec.kind == "note"
        and mb0.x - 1 <= rec.bbox.x + rec.bbox.width / 2 <= mb0.x + mb0.width + 1
    )
    assert len(parens_centers) == len(plain_centers) == 5
    for p1, p2, a1, a2 in zip(
        parens_centers, parens_centers[1:], plain_centers, plain_centers[1:]
    ):
        g_parens, g_plain = p2 - p1, a2 - a1
        assert abs(g_parens - g_plain) <= 0.15 * g_plain + 1.0, (
            f"parenthesis lyric distorted note gap: {g_parens:.2f} vs plain {g_plain:.2f}"
        )


def test_kd_has_no_redundant_extender_under_slur() -> None:
    page = _render_kd_page()
    extend_lines = [
        n for n in page.scene.nodes if str(n.attrs.get("class", "")) == "lyric-extend"
    ]
    slur_box = sorted(page.scene.measure_boxes, key=lambda m: m.index)[1]
    under_slur = [
        n
        for n in extend_lines
        if slur_box.x
        <= (float(n.attrs["x1"]) + float(n.attrs["x2"])) / 2
        <= slur_box.x + slur_box.width
    ]
    assert under_slur == [], (
        f"unexpected lyric-extend lines under the slur: {[n.attrs for n in under_slur]}"
    )


def test_default_a4_lyric_typography_matches_publication_tier() -> None:
    text = "title=出版档测试\n1=C\n4/4\nq5 q6 q5 q4 h3 |\n/L: q春 q风 q细 q雨 h{无声} & q明 q月 q清 q风 h{几时有}/\n"
    scores = [p.score for p in parse_jianpu_parts(text)]
    r = _a4_renderer(RenderOptions(title=scores[0].title), A4LayoutOptions())
    page = r.render_scores(scores, title=scores[0].title)[0]
    cs = page.scene.coordinate_scale
    mm_per_su = 210.0 / (page.scene.width / cs)
    pt_per_su = mm_per_su * 72 / 25.4

    lyr_nodes = [
        n for n in page.scene.nodes if str(n.attrs.get("class", "")) == "lyric"
    ]
    assert lyr_nodes
    lyric_size_pt = float(lyr_nodes[0].attrs["font-size"]) * pt_per_su
    assert 9.0 <= lyric_size_pt <= 10.5, (
        f"lyric font size {lyric_size_pt:.2f}pt outside 小五~五号 tier"
    )

    reg = font_registry()
    bases = sorted({round(float(n.attrs["y"]), 2) for n in lyr_nodes})
    assert len(bases) == 2
    v1_top = min(
        float(n.attrs["y"])
        + reg.ink_bounds(n.text, float(n.attrs["font-size"]), 500)[1]
        for n in lyr_nodes
        if abs(float(n.attrs["y"]) - bases[0]) < 3
    )
    # beams/rhythm lines above lyrics: find their bottoms
    beam_bottoms = []
    for n in page.scene.nodes:
        if str(n.attrs.get("class", "")) == "duration-line beam-line":
            beam_bottoms.append(
                max(float(n.attrs["y1"]), float(n.attrs["y2"]))
                + float(n.attrs["stroke-width"]) / 2
            )
    assert beam_bottoms
    gap_mm = (v1_top - max(b for b in beam_bottoms if b < v1_top)) * mm_per_su
    assert 2.3 <= gap_mm <= 3.8, (
        f"first verse gap above {gap_mm:.2f}mm not in print tier"
    )

    # Inter-verse ink gap (measure actual bottoms of v1 and tops of v2 in same x region)
    v1_bottoms = [
        float(n.attrs["y"])
        + reg.ink_bounds(n.text, float(n.attrs["font-size"]), 500)[3]
        for n in lyr_nodes
        if abs(float(n.attrs["y"]) - bases[0]) < 3
    ]
    v2_tops = [
        float(n.attrs["y"])
        + reg.ink_bounds(n.text, float(n.attrs["font-size"]), 500)[1]
        for n in lyr_nodes
        if abs(float(n.attrs["y"]) - bases[1]) < 3
    ]
    v_gap_mm = (min(v2_tops) - max(v1_bottoms)) * mm_per_su
    assert 1.3 <= v_gap_mm <= 2.2, f"inter-verse gap {v_gap_mm:.2f}mm not in print tier"


def test_lyric_baseline_clears_below_range_layout() -> None:
    events = [
        Event(
            "note",
            Fraction(1),
            [JianpuPitch(index + 1)],
            start=Fraction(index),
        )
        for index in range(4)
    ]
    measure = Measure(
        "1",
        duration=Fraction(4),
        events=events,
        text_blocks=[
            TextBlock("春", role="lyric", start=Fraction(0), duration=Fraction(1))
        ],
        ranges=[
            RangeSegment(
                sign="8-",
                start=Fraction(0),
                end=Fraction(4),
                progress=Fraction(0),
                finish=Fraction(1),
                above=False,
                lane=1,
            )
        ],
    )
    style = PublicationStyle()
    spans = [
        (event.start, event.start + event.duration, 100 + index * 80)
        for index, event in enumerate(events)
    ]

    layouts = _measure_text_layout(measure, 0, 500, 0, style, event_spans=spans)
    range_layout = next(item for item in layouts if item.role == "range")
    lyric_layout = next(item for item in layouts if item.role == "lyric")

    assert lyric_layout.bbox.y >= (
        range_layout.bbox.y + range_layout.bbox.height + style.lyric_clearance
    )
