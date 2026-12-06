from __future__ import annotations

from pydantic import BaseModel, Field

from ..common.types import (
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
    TargetKeyOrAuto,
)
from ..provenance.schemas import RenderedTextBlock, SourceTextAttachment, TextAnchor
from ..syntax.schemas import SyntaxDiagnostic
from .layout import PUBLICATION_ENGINE_VERSION, A4LayoutRequest


class RenderPageMeasureRange(BaseModel):
    source_page_index: int
    start_measure_number: int | None = None
    end_measure_number: int | None = None


class RenderPageMeasureBox(BaseModel):
    """A rendered measure's clickable rectangle plus its source range.

    ``source_start``/``source_end`` are UTF-16 offsets into the *page body*
    text that produced this page, matching the live-preview contract. Clients
    that splice edits back into the whole document must add the page body's
    own offset in the original text (see ``jianpuPageSectionBodyOffset``).

    ``(part_index, index)`` is the join key: ``index`` restarts per part, so
    ``index`` alone is ambiguous in multi-part scores.
    """

    index: int
    part_index: int
    x: float
    y: float
    width: float
    height: float
    measure_number: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    raw_text: str = ""
    source_page_index: int | None = None


class RenderPageOcrText(BaseModel):
    page_index: int
    ocr_text: str


class RenderedSvgPage(BaseModel):
    svg_file_id: str
    page_index: int
    page_width: float
    page_height: float
    measure_ranges: list[RenderPageMeasureRange] = []
    measure_boxes: list[RenderPageMeasureBox] = []
    ocr_text: str | None = None
    render_map_file_id: str | None = None
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None
    text_blocks: list[RenderedTextBlock] = []
    engine_version: str = PUBLICATION_ENGINE_VERSION
    layout_key: str = ""
    document_revision: str | None = None


class RenderJianpuSvgRequest(A4LayoutRequest):
    musicxml_file_id: str
    page_image_file_id: str | None = None
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile | None = None
    show_measure_numbers: bool | None = None
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    title: str | None = None


class RenderJianpuSvgResponse(BaseModel):
    svg_file_id: str
    pages: list[RenderedSvgPage] = []


class RenderJianpuTextSvgRequest(A4LayoutRequest):
    jianpu_text: str | None = None
    jianpu_file_id: str | None = None
    page_image_file_id: str | None = None
    ocr_text: str | None = None
    include_ocr_text: bool = True
    show_measure_numbers: bool | None = None
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    title: str | None = None
    text_anchors: list[TextAnchor] = []


class MeasurePreviewRequest(BaseModel):
    """Render a single measure slice for instant edit feedback.

    The client already knows a measure's exact source range, so it sends only
    that slice plus the surrounding header context. This avoids parsing the
    whole document, which is what makes the preview instant.
    """

    measure_text: str
    context: str = ""
    initial_measure_number: int = Field(default=1, ge=1)
    jianpu_break_beams_at_beat: bool = True


class MeasurePreviewResponse(BaseModel):
    svg: str | None = None
    error: SyntaxDiagnostic | None = None


class LiveJianpuSvgRequest(BaseModel):
    jianpu_text: str
    cursor_offset: int | None = None
    title: str | None = None
    show_measure_numbers: bool | None = False
    show_title: bool = False
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    jianpu_break_beams_at_beat: bool = True


class LiveJianpuSvgResponse(BaseModel):
    svg: str
    jianpu_text: str
    warnings: list[SyntaxDiagnostic] = Field(default_factory=list)


class LiveJianpuDocumentRequest(BaseModel):
    jianpu_text: str
    initial_measure_number: int = Field(default=1, ge=1)
    jianpu_break_beams_at_beat: bool = True


class LiveJianpuMeasureBox(BaseModel):
    x: float
    y: float
    width: float
    height: float


class LiveJianpuMeasurePreview(BaseModel):
    index: int
    part_index: int
    page_index: int
    part_name: str = ""
    measure_index: int
    measure_number: int
    source_start: int
    source_end: int
    raw_text: str
    box: LiveJianpuMeasureBox | None = None
    error: SyntaxDiagnostic | None = None
    warnings: list[SyntaxDiagnostic] = Field(default_factory=list)


class LiveJianpuSegmentPreview(BaseModel):
    index: int
    part_index: int
    page_index: int
    part_name: str = ""
    title: str = ""
    target_key: str = "C"
    beats: int = 4
    beat_type: int = 4
    tempo: int | None = None
    header_start: int
    header_end: int
    header_text: str
    tail_start: int
    tail_end: int
    tail_text: str
    svg: str | None = None
    width: float | None = None
    height: float | None = None
    error: SyntaxDiagnostic | None = None
    measures: list[LiveJianpuMeasurePreview] = Field(default_factory=list)


class LiveJianpuDocumentResponse(BaseModel):
    segments: list[LiveJianpuSegmentPreview] = Field(default_factory=list)
    jianpu_text: str


class RenderJianpuTextSvgResponse(BaseModel):
    svg_file_id: str
    pages: list[RenderedSvgPage] = []
    ocr_text: str | None = None
    jianpu_text: str | None = None


class NormalizeJianpuTextRequest(BaseModel):
    jianpu_text: str
    title: str | None = None


class NormalizeJianpuTextResponse(BaseModel):
    jianpu_text: str


class FinalRenderRequest(A4LayoutRequest):
    musicxml_file_id: str
    page_image_file_id: str | None = None
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile | None = None
    show_measure_numbers: bool | None = None
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    title: str | None = None


class FinalRenderResponse(BaseModel):
    svg_file_id: str
    pages: list[RenderedSvgPage] = []
    page_width: float
    page_height: float


class PreservingLayoutRequest(BaseModel):
    musicxml_file_id: str
    page_image_file_id: str
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile | None = None
    show_measure_numbers: bool | None = None
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    title: str | None = None


class PreservingLayoutResponse(BaseModel):
    svg_file_id: str
    page_width: float
    page_height: float


class BatchRenderPageRequest(BaseModel):
    musicxml_file_id: str | None = None
    jianpu_text: str | None = None
    jianpu_file_id: str | None = None
    input_file_name: str | None = None
    page_image_file_id: str | None = None
    source_map_file_id: str | None = None
    ocr_text: str | None = None
    text_attachments: list[SourceTextAttachment] = []
    include_ocr_text: bool = False
    title: str | None = None
    source_page_index: int | None = Field(default=None, ge=0)
    text_anchors: list[TextAnchor] = []


class BatchRenderRequest(A4LayoutRequest):
    pages: list[BatchRenderPageRequest]
    source_pages: list[BatchRenderPageRequest] = []
    render_page_ocr_texts: list[RenderPageOcrText] = []
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile | None = None
    show_measure_numbers: bool | None = None
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int = Field(default=1, ge=1)
    title: str | None = None


class BatchRenderResponse(BaseModel):
    svg_file_id: str
    pages: list[RenderedSvgPage]
    page_width: float
    page_height: float
