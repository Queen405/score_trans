from __future__ import annotations

from pathlib import Path

import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.exec.render.actions import RenderActions
from score_trans.models.common.errors import JianpuMeasureCountError
from score_trans.models.render.schemas import (
    BatchRenderPageRequest,
    BatchRenderRequest,
    RenderPageOcrText,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService

BROKEN_TEXT = "1=C\n4/4\n1 2 3 4 | 5 6 INVALID 7 | 1 2 3 4 |"
MULTI_PART_BROKEN_TEXT = (
    '// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 | 5 6 INVALID 7 | 1 2 3 4 |\n'
    '// @part 2 name="B"\n1=C\n4/4\n5 6 7 1 | 2 3 4 5 | 6 7 1 2 |'
)


def _uploads(tmp_path: Path) -> UploadService:
    return UploadService(ToolConfig(work_dir=tmp_path / "work"))


def test_strict_parse_still_rejects_measure_syntax_error() -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_parts(BROKEN_TEXT)


def test_recovering_parse_marks_only_the_broken_measure() -> None:
    parts = parse_jianpu_parts(BROKEN_TEXT, recover=True)

    assert len(parts) == 1
    measures = parts[0].score.measures
    assert len(measures) == 3
    assert measures[0].syntax_error is None
    assert measures[1].syntax_error is not None
    assert "INVALID" in measures[1].syntax_error
    assert measures[2].syntax_error is None
    assert measures[1].source_start_utf16 == 18
    assert measures[1].source_end_utf16 == 33
    assert BROKEN_TEXT[18:33] == "5 6 INVALID 7 |"


def test_batch_render_keeps_broken_measure_and_marks_it(tmp_path: Path) -> None:
    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                BatchRenderPageRequest(
                    jianpu_text=BROKEN_TEXT,
                    source_page_index=0,
                )
            ]
        )
    )

    assert len(response.pages) == 1
    page = response.pages[0]
    svg = uploads.get_path(page.svg_file_id)
    assert svg is not None
    svg_text = svg.read_text(encoding="utf-8")

    assert 'data-syntax-error="1"' in svg_text
    assert 'data-syntax-error-over-content="0"' in svg_text
    assert "语法错误" in svg_text
    # The two valid measures still render on both sides of the broken one.
    assert svg_text.count('class="note"') >= 8
    assert [box.measure_number for box in page.measure_boxes] == [1, 2, 3]
    broken = page.measure_boxes[1]
    assert broken.source_start == 18
    assert broken.source_end == 33
    assert BROKEN_TEXT[broken.source_start : broken.source_end] == "5 6 INVALID 7 |"


def test_trailing_marker_error_keeps_notes_readable(tmp_path: Path) -> None:
    """A dangling slide at EOF marks the last measure without hiding its notes."""
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 ^lh"
    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                BatchRenderPageRequest(jianpu_text=text, source_page_index=0),
            ]
        )
    )

    page = response.pages[0]
    svg = uploads.get_path(page.svg_file_id)
    assert svg is not None
    svg_text = svg.read_text(encoding="utf-8")

    assert 'data-syntax-error="1"' in svg_text
    # The measure still has its four notes, so the marker must not fill the
    # staff or put the label on top of the note heads.
    assert 'data-syntax-error-over-content="1"' in svg_text
    assert svg_text.count('class="note"') == 8
    assert [box.measure_number for box in page.measure_boxes] == [1, 2]
    assert (
        text[page.measure_boxes[1].source_start : page.measure_boxes[1].source_end]
        == "5 6 7 1"
    )


def test_batch_render_does_not_mark_valid_measures(tmp_path: Path) -> None:
    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                BatchRenderPageRequest(
                    jianpu_text="1=C\n4/4\n1 2 3 4 | 5 6 7 1 |",
                    source_page_index=0,
                )
            ]
        )
    )

    svg = uploads.get_path(response.pages[0].svg_file_id)
    assert svg is not None
    assert 'data-syntax-error="1"' not in svg.read_text(encoding="utf-8")


def test_history_style_batch_render_tolerates_a_broken_measure(
    tmp_path: Path,
) -> None:
    """History rebuild sends source pages and OCR alongside the text."""
    uploads = _uploads(tmp_path)
    page = BatchRenderPageRequest(
        jianpu_text=BROKEN_TEXT,
        source_page_index=0,
        input_file_name="history-page.png",
        text_anchors=[],
        text_attachments=[],
    )
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[page],
            source_pages=[page],
            render_page_ocr_texts=[
                RenderPageOcrText(page_index=0, ocr_text=""),
            ],
            initial_measure_number=1,
        )
    )

    assert len(response.pages) == 1
    assert [box.measure_number for box in response.pages[0].measure_boxes] == [
        1,
        2,
        3,
    ]


def test_batch_render_tolerates_a_broken_lyric_block(tmp_path: Path) -> None:
    """A lyric lane mismatch must not block rendering; the measure is marked."""
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 1 2 3 4 |\n/L: 一 & 二 | 三 /\n"
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_parts(text)

    parts = parse_jianpu_parts(text, recover=True)
    measures = parts[0].score.measures
    assert len(measures) == 3
    assert measures[0].syntax_error is None
    assert measures[1].syntax_error is not None
    assert "&" in measures[1].syntax_error
    assert measures[2].syntax_error is None

    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[BatchRenderPageRequest(jianpu_text=text, source_page_index=0)]
        )
    )
    page = response.pages[0]
    svg = uploads.get_path(page.svg_file_id)
    assert svg is not None
    svg_text = svg.read_text(encoding="utf-8")

    assert 'data-syntax-error="1"' in svg_text
    assert 'data-syntax-error-over-content="1"' in svg_text
    # The measures before the error keep their lyrics; the broken measure
    # keeps its notes instead of disappearing.
    assert svg_text.count('class="lyric"') == 2
    assert svg_text.count('class="note"') >= 12
    assert [box.measure_number for box in page.measure_boxes] == [1, 2, 3]


def test_unterminated_lyric_block_renders_with_a_marker(tmp_path: Path) -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n/L: 春 眠 | 晓 晓"
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_parts(text)

    parts = parse_jianpu_parts(text, recover=True)
    measures = parts[0].score.measures
    assert len(measures) == 2
    assert measures[1].syntax_error is not None
    assert "结束符" in measures[1].syntax_error

    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[BatchRenderPageRequest(jianpu_text=text, source_page_index=0)]
        )
    )
    page = response.pages[0]
    svg = uploads.get_path(page.svg_file_id)
    assert svg is not None
    svg_text = svg.read_text(encoding="utf-8")

    assert 'data-syntax-error="1"' in svg_text
    assert 'data-syntax-error-over-content="1"' in svg_text
    # The unclosed block is still read as lyrics up to the end of the page.
    assert svg_text.count('class="lyric"') == 4
    assert [box.measure_number for box in page.measure_boxes] == [1, 2]


def test_multi_part_broken_measure_keeps_parts_aligned(tmp_path: Path) -> None:
    uploads = _uploads(tmp_path)
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                BatchRenderPageRequest(
                    jianpu_text=MULTI_PART_BROKEN_TEXT,
                    source_page_index=0,
                )
            ]
        )
    )

    page = response.pages[0]
    svg = uploads.get_path(page.svg_file_id)
    assert svg is not None
    assert 'data-syntax-error="1"' in svg.read_text(encoding="utf-8")
    # The placeholder keeps three measures in each part, so the parts still
    # line up measure-for-measure on the page.
    assert [box.measure_number for box in page.measure_boxes] == [1, 1, 2, 2, 3, 3]


def test_multi_part_measure_count_mismatch_has_a_dedicated_error(
    tmp_path: Path,
) -> None:
    text = (
        '// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n'
        '// @part 2 name="B"\n1=C\n4/4\n5 6 7 1 |'
    )

    with pytest.raises(JianpuMeasureCountError) as excinfo:
        RenderActions(uploads=_uploads(tmp_path)).render_batch_a4(
            BatchRenderRequest(
                pages=[
                    BatchRenderPageRequest(
                        jianpu_text=text,
                        source_page_index=0,
                    )
                ]
            )
        )

    assert excinfo.value.error_code == "jianpu_measure_count"
    message = str(excinfo.value)
    assert "第 1 页" in message
    assert "A=2" in message
    assert "B=1" in message
