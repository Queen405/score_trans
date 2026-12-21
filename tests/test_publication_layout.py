from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.common.errors import RenderError
from score_trans.services.render.engraving.renderer import PublicationRenderer
from score_trans.services.render.engraving.style import PublicationStyle


def _parts(count: int = 2):
    parts = []
    for index in range(count):
        score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 | 5 6 7 1 |")
        score.part_index = index
        score.part_count = count
        score.part_name = f"声部 {index + 1}"
        parts.append(score)
    return parts


def test_multi_part_numbers_labels_and_barlines_are_systemic() -> None:
    page = PublicationRenderer().render_scores(_parts(), title="层次")[0]
    root = ET.fromstring(page.svg)
    numbers = [
        node
        for node in root.iter()
        if "measure-no" in node.attrib.get("class", "").split()
    ]
    names = [
        node
        for node in root.iter()
        if "part-name" in node.attrib.get("class", "").split()
    ]
    measures = [node for node in root.iter() if node.attrib.get("class") == "measure"]
    assert len(numbers) == 2
    assert len(names) == 2
    assert len(measures) == 2
    assert len({(node.attrib["y1"], node.attrib["y2"]) for node in measures}) == 2
    assert all(node.attrib["x1"] == node.attrib["x2"] for node in measures)


def test_continuation_pages_use_running_title_and_no_repeated_part_names() -> None:
    parts = []
    for index in range(2):
        score = parse_jianpu_score("1=C\n4/4\n" + "1 2 3 4 | " * 18)
        score.part_index = index
        score.part_count = 2
        score.part_name = f"声部 {index + 1}"
        parts.append(score)
    pages = PublicationRenderer().render_scores(
        parts, title="长曲", page_width=900, page_height=700
    )
    assert len(pages) > 1
    assert 'class="part-name"' in pages[0].svg
    assert all('class="part-name"' not in page.svg for page in pages[1:])
    assert all('class="score-title"' not in page.svg for page in pages[1:])
    assert all('class="continuation-title"' in page.svg for page in pages[1:])


@pytest.mark.parametrize("count", [0, 5, 8])
def test_zero_side_margins_keep_opening_repeats_and_part_label_on_paper(
    count: int,
) -> None:
    parts = _parts(3)
    for index, part in enumerate(parts):
        part.part_name = "Piano" if index < 2 else "Viola"
        part.measures[0].repeat_start = True
        part.measures[-1].repeat_end = True
    style = PublicationStyle(margin_left=0, margin_right=0, measures_per_system=count)
    page = PublicationRenderer(style).render_scores(parts)[0]
    labels = [
        record.bbox
        for record in page.scene.geometry_records
        if record.kind == "part-name"
    ]
    notes = [
        record.bbox for record in page.scene.geometry_records if record.kind == "note"
    ]
    assert len(labels) == 2
    connector = next(
        record.bbox
        for record in page.scene.geometry_records
        if record.kind == "system-connector"
    )
    assert all(label.x >= connector.x + connector.width + 1.99 for label in labels)
    assert labels[0].y + labels[0].height < min(box.y for box in notes)
    # 同一架钢琴的两行共用花括号，外侧中提琴不属于这组。
    [brace] = [r.bbox for r in page.scene.geometry_records if r.kind == "system-brace"]
    assert 0 <= brace.x < brace.x + brace.width < connector.x
    assert brace.height < connector.height
    assert not any(r.kind == "system-bracket" for r in page.scene.geometry_records)
    assert not any(
        issue["kind"] in {"page-overflow", "geometry-overlap"}
        for issue in page.scene.geometry_issues
    )


def test_header_stacks_meter_and_places_tempo_on_second_line() -> None:
    score = parse_jianpu_score("title=Header\ntempo=84\n1=Bb\n12/8\n1 2 3 4 |")
    page = PublicationRenderer().render_scores([score])[0]
    root = ET.fromstring(page.svg)
    meta = next(node for node in root.iter() if node.get("class") == "score-meta")
    assert meta.get("aria-label") == "1=Bb    12/8    ♩=84"
    boxes = {
        record.kind: record.bbox
        for record in page.scene.geometry_records
        if record.kind.startswith("score-")
    }
    key, tempo = boxes["score-key"], boxes["score-tempo"]
    numerator, rule, denominator = (
        boxes["score-meter-numerator"],
        boxes["score-meter-rule"],
        boxes["score-meter-denominator"],
    )
    assert key.x + key.width < rule.x
    assert numerator.y + numerator.height < rule.y
    assert rule.y + rule.height < denominator.y
    assert tempo.y > max(key.y + key.height, denominator.y + denominator.height)
    assert tempo.x == pytest.approx(key.x)


def test_large_title_wraps_and_running_header_preserves_full_label() -> None:
    text = "春江花月夜合奏谱 · 第一声部与第二声部的演奏对照 " * 2
    text = text.strip()
    score = parse_jianpu_score("1=C\n4/4\n" + "1 2 3 4 | " * 40)
    style = PublicationStyle(
        page_width=800,
        page_height=930,
        margin_top=0,
        title_size=76,
        annotation_size=25,
        measures_per_system=4,
    )
    pages = PublicationRenderer(style).render_scores([score], title=text)
    assert len(pages) > 1
    first_root = ET.fromstring(pages[0].svg)
    first_title = next(
        node for node in first_root.iter() if node.get("class") == "score-title"
    )
    assert first_title.get("aria-label") == text
    lines = [
        record.bbox
        for record in pages[0].scene.geometry_records
        if record.kind == "score-title-line"
    ]
    meta = next(
        record.bbox
        for record in pages[0].scene.geometry_records
        if record.kind == "score-meta"
    )
    assert len(lines) > 1 and all(
        line.y >= 0 and line.x >= style.margin_left for line in lines
    )
    assert max(line.y + line.height for line in lines) < meta.y
    continuation = next(
        node
        for node in pages[1].scene.nodes
        if node.attrs.get("class") == "continuation-title"
    )
    assert continuation.text and continuation.text.endswith("…")
    assert continuation.attrs["aria-label"] == text
    assert not any(
        issue["kind"] == "page-overflow"
        for page in pages
        for issue in page.scene.geometry_issues
    )


def test_title_too_tall_for_first_system_has_a_specific_error() -> None:
    style = PublicationStyle(page_width=640, page_height=650, title_size=70)
    with pytest.raises(RenderError, match="标题和首个谱行"):
        PublicationRenderer(style).render_scores(
            _parts(), title="长标题换行压力样例" * 20
        )


def test_large_title_avoids_leaving_two_characters_on_last_line() -> None:
    title = "《西班牙浪漫曲》吉他独奏与演奏记号参考"
    style = PublicationStyle(
        page_width=1409, title_size=77.5, margin_left=67, margin_right=67
    )
    page = PublicationRenderer(style).render_scores(_parts(1), title=title)[0]
    title_group = next(
        node for node in page.scene.nodes if node.attrs.get("class") == "score-title"
    )
    widths = [
        record.bbox.width
        for record in page.scene.geometry_records
        if record.kind == "score-title-line"
    ]
    assert len(widths) == 2
    assert min(widths) > 0.7 * max(widths)
    assert "".join(node.text or "" for node in title_group.children) == title
