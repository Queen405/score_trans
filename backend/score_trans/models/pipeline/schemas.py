from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ...models.common.messages import LocalizedMessage
from ..common.types import (
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
    PolyphonyMode,
    TargetKeyOrAuto,
)
from ..convert.schemas import MusicXmlNotationOptions
from ..provenance.schemas import SourceTextAttachment, TextAnchor
from ..render.layout import A4LayoutRequest
from ..render.schemas import RenderedSvgPage


class PipelineOptions(A4LayoutRequest):
    omr_engine: Literal["audiveris", "copista-cpu", "copista-cuda"] | None = None
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile = "general"
    polyphony_mode: PolyphonyMode = "auto"
    measure_number_mode: MeasureNumberMode = "all"
    title: str | None = None


class PipelineByFileIdRequest(PipelineOptions):
    history_page_id: int | None = Field(default=None, ge=1)
    file_id: str


class PipelineResponse(BaseModel):
    kind: Literal["pipeline"] = "pipeline"
    musicxml_file_id: str
    musicxml_text: str = ""
    omr_file_id: str | None = None
    jianpu_text: str
    jianpu_file_id: str
    svg_file_id: str = Field(
        description="首个预览页的文件 ID。仅预览失败时为空字符串。"
    )
    render_pages: list[RenderedSvgPage] = Field(
        description="识别预览。渲染失败时返回空列表，warnings 中保留失败原因。"
    )
    ocr_text: str = ""
    overlay_file_id: str | None = None
    source_map_file_id: str | None = None
    overlay_svg_file_id: str | None = None
    text_anchors: list[TextAnchor] = []
    text_attachments: list[SourceTextAttachment] = []
    text_hash: str = ""
    warnings: list[LocalizedMessage] = []
    notation_options: MusicXmlNotationOptions | None = None
