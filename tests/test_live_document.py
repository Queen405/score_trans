from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from score_trans.api.app import create_app
from score_trans.domain.parse.live_jianpu import collect_live_document
from score_trans.services.render.main import render_live_document_preview
from score_trans.services.render.options import RenderOptions


def _utf16_slice(text: str, start: int, end: int) -> str:
    encoded = text.encode("utf-16-le")
    return encoded[start * 2 : end * 2].decode("utf-16-le")


def _preview_options() -> RenderOptions:
    return RenderOptions(
        title="",
        width=800,
        margin=24,
        show_measure_numbers=False,
        show_title=False,
        show_page_number=False,
    )


def test_document_preview_isolates_broken_measure_and_keeps_raw_source() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 INVALID 7 | 1 2 3 4 |"
    segments = collect_live_document(text)

    assert len(segments) == 1
    segment = segments[0]
    assert segment.error is None
    assert [measure.measure_number for measure in segment.measures] == [1, 2, 3]
    assert segment.measures[0].error is None
    assert segment.measures[1].error is not None
    assert "INVALID" in segment.measures[1].error.message
    assert segment.measures[2].error is None
    assert segment.measures[1].raw_text == "5 6 INVALID 7 |"
    for measure in segment.measures:
        assert text[measure.source_start : measure.source_end] == measure.raw_text


def test_document_preview_reports_headers_tails_pages_and_numbers() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=F\n3/4\ntempo=80\n1 2 3 4 |\n'
        '// @page 2\n// @part 1 name="A"\n1=C\n4/4\nw5 |\n'
        "/L: 一 | 二 /\n"
    )
    segments = collect_live_document(text, initial_measure_number=10)

    assert [segment.page_index for segment in segments] == [0, 1]
    assert segments[0].header_text == "1=F\n3/4\ntempo=80"
    assert segments[0].tail_text == ""
    # 后续页第一个声部的页眉包含 @part 行，与严格解析的正文起点一致。
    assert segments[1].header_text == '// @part 1 name="A"\n1=C\n4/4'
    assert segments[1].tail_text == "/L: 一 | 二 /"
    assert segments[0].measures[0].measure_number == 10
    assert segments[1].measures[0].measure_number == 11
    for segment in segments:
        assert (
            _utf16_slice(text, segment.header_start, segment.header_end)
            == segment.header_text
        )
        assert (
            _utf16_slice(text, segment.tail_start, segment.tail_end)
            == segment.tail_text
        )


def test_document_preview_inherits_key_meter_and_tempo_across_segments() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n'
        "tempo=75\n1=G\n6/8\n1 2 3 |\n"
        '// @part 2 name="B"\n1 2 3 |\n'
        '// @page 2\n// @part 1 name="A"\n1 2 3 |\n'
        "tempo=90\n2 3 4 |\n"
        '// @part 2 name="B"\n5 6 7 |\n'
        '// @page 3\n// @part 1 name="A"\n1 2 3 |'
    )

    segments = collect_live_document(text)

    assert [
        (segment.target_key, segment.beats, segment.beat_type, segment.tempo)
        for segment in segments
    ] == [
        ("G", 6, 8, 75),
        ("G", 6, 8, 75),
        ("G", 6, 8, 75),
        ("G", 6, 8, 90),
        ("G", 6, 8, 90),
    ]
    # 继承值只用于预览/布局，不写进可编辑的页眉源码。
    assert segments[2].header_text == '// @part 1 name="A"'
    assert segments[4].header_text == '// @part 1 name="A"'


def test_document_preview_uses_page_tail_state_without_rewriting_header() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\ntempo=75\n1=G\n6/8\n1 2 3 |\n'
        "tempo=90\n4/4\n1=C\n"
        '// @page 2\n// @part 1 name="A"\n1 2 3 4 |'
    )
    first, second = collect_live_document(text)
    assert (first.target_key, first.beats, first.beat_type, first.tempo) == (
        "G",
        6,
        8,
        75,
    )
    assert (second.target_key, second.beats, second.beat_type, second.tempo) == (
        "C",
        4,
        4,
        90,
    )
    assert second.header_text == '// @part 1 name="A"'


def test_document_preview_offsets_are_utf16_with_bom_and_crlf() -> None:
    text = (
        '\ufeff// @page 1 name="🎵.png"\r\n'
        '// @part 1 name="高音🎻"\r\n'
        "1=C\r\n4/4\r\n"
        "1 2 3 4 | 5 6 7 1 |\r\n"
        "/L: 一 🎵 | 二 /\r\n"
    )
    segments = collect_live_document(text)

    assert len(segments) == 1
    segment = segments[0]
    assert segment.part_name == "高音🎻"
    assert segment.header_text == "1=C\r\n4/4"
    assert segment.tail_text == "/L: 一 🎵 | 二 /"
    for measure in segment.measures:
        assert (
            _utf16_slice(text, measure.source_start, measure.source_end)
            == measure.raw_text
        )
    assert segment.measures[1].raw_text == "5 6 7 1 |"


def test_document_preview_keeps_marker_damage_local() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=C\n4/4\nw1 |\n'
        '// @part name="坏掉"\n1=C\n4/4\nw2 |\n'
        '// @page 3\n// @part 1 name="A"\n1=C\n4/4\nw3 |'
    )
    segments = collect_live_document(text)

    assert len(segments) == 3
    assert segments[0].error is None
    assert segments[1].error is not None
    assert "标记" in segments[1].error.message
    assert segments[2].error is None
    assert segments[0].measures[0].raw_text == "w1 |"
    assert segments[2].measures[0].raw_text == "w3 |"


def test_document_preview_uses_measure_instrument_profile() -> None:
    text = "instrument=guzheng\n1=C\n4/4\nw1 |\ninstrument=general\nw2 |"
    segment = collect_live_document(text)[0]

    assert segment.measures[0].score.instrument_profile == "guzheng"
    assert segment.measures[1].score.instrument_profile == "general"


def test_document_preview_renders_the_whole_segment_and_projects_endings() -> None:
    text = "1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1' 2' 1' |"
    response = render_live_document_preview(text, _preview_options())
    segment = response.segments[0]
    measures = segment.measures
    svg = segment.svg or ""

    assert len(measures) == 3
    assert all(measure.error is None for measure in measures)
    assert segment.svg is not None
    assert "<svg" in svg
    assert 'data-ending-number="1"' in svg
    assert svg.count('class="ending-line"') >= 1
    assert svg.count('class="ending-hook"') >= 2
    assert 'data-ending-number="2"' in svg
    assert all(measure.box is not None for measure in measures)


def test_document_preview_returns_measure_boxes_for_inline_hit_testing() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 1 - - - | 5 6 7 1 |"
    response = render_live_document_preview(text, _preview_options())
    segment = response.segments[0]
    boxes = [measure.box for measure in segment.measures]

    assert segment.width is not None and segment.height is not None
    assert all(box is not None for box in boxes)
    assert boxes[0] is not None and boxes[1] is not None
    assert boxes[0].x < boxes[1].x
    assert boxes[0].y == boxes[1].y
    assert boxes[0].width > 0 and boxes[0].height > 0
    assert segment.measures[2].error is not None
    assert segment.measures[2].box is not None


def test_document_preview_lays_out_measures_as_one_standard_system() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 1 - - - | 5 6 7 1 |"
    response = render_live_document_preview(text, _preview_options())
    segment = response.segments[0]
    boxes = [measure.box for measure in segment.measures]
    svg = segment.svg or ""

    assert len(boxes) == 4
    assert all(box is not None for box in boxes)
    # 四个小节排在同一行系统里，按 x 连续向右，而不是每个小节各占一行。
    assert len({round(box.y, 3) for box in boxes if box is not None}) == 1
    for current, following in zip(boxes, boxes[1:]):
        assert current is not None and following is not None
        assert current.x + current.width == pytest.approx(following.x)
    # 小节之间 3 条普通小节线，末尾是双小节线（细线 + 粗线）。
    assert svg.count('class="measure"') == 3
    assert svg.count('class="measure terminal-barline"') == 2


def test_document_preview_keeps_a_rendered_page_for_a_broken_measure() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 INVALID 7 | 1 2 3 4 |"
    response = render_live_document_preview(text, _preview_options())
    segment = response.segments[0]
    measures = segment.measures

    assert segment.svg is not None
    assert "<svg" in segment.svg
    assert measures[0].error is None
    assert measures[1].error is not None
    assert measures[2].error is None
    assert all(measure.box is not None for measure in measures)


def test_live_document_api_returns_segment_svg_and_measure_boxes() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 INVALID 7 | 1 2 3 4 |"
    client = TestClient(create_app(auth_disabled=True))
    response = client.post(
        "/render/jianpu-live-document",
        json={"jianpu_text": text},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["jianpu_text"] == text
    assert len(data["segments"]) == 1
    segment = data["segments"][0]
    assert segment["header_text"] == "1=C\n4/4"
    assert len(segment["measures"]) == 3
    assert "<svg" in segment["svg"]
    assert segment["width"] is not None and segment["height"] is not None
    assert segment["measures"][0]["box"] is not None
    assert segment["measures"][1]["raw_text"] == "5 6 INVALID 7 |"
    assert segment["measures"][1]["error"]["severity"] == "error"
    assert segment["measures"][1]["box"] is not None
    assert segment["measures"][2]["box"] is not None


def test_live_document_api_returns_segment_marker_errors() -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\n1=C\n4/4\nw1 |\n'
        '// @part name="坏"\n1=C\n4/4\nw2 |'
    )
    client = TestClient(create_app(auth_disabled=True))
    response = client.post(
        "/render/jianpu-live-document",
        json={"jianpu_text": text},
    )

    assert response.status_code == 200
    segments = response.json()["segments"]
    assert len(segments) == 2
    assert segments[0]["error"] is None
    assert "<svg" in segments[0]["svg"]
    assert segments[1]["error"] is not None
    assert "标记" in segments[1]["error"]["message"]
    assert segments[1]["svg"] is None
    assert segments[1]["measures"] == []
