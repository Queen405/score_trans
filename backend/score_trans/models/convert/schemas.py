from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ...models.common.messages import LocalizedMessage
from ..common.types import (
    AccidentalMode,
    InstrumentProfile,
    PolyphonyMode,
    TargetKeyOrAuto,
)
from ..provenance.schemas import SourceTextAttachment, TextAnchor


class MusicXmlNotationOptions(BaseModel):
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile | None = None
    polyphony_mode: PolyphonyMode = "auto"


class MusicXmlBatchPage(BaseModel):
    page_id: str = Field(min_length=1)
    kind: Literal["musicxml", "text", "gap"]
    musicxml_file_id: str | None = None
    working_musicxml: str | None = None
    jianpu_text: str | None = None
    options: MusicXmlNotationOptions | None = None
    text_attachments: list[SourceTextAttachment] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_source(self) -> MusicXmlBatchPage:
        if self.kind == "musicxml" and not (
            self.musicxml_file_id or self.working_musicxml
        ):
            raise ValueError("缺少 MusicXML 来源")
        if self.kind == "text" and not (self.jianpu_text or "").strip():
            raise ValueError("缺少简谱文本")
        return self


class MusicXmlToJianpuRequest(MusicXmlNotationOptions):
    musicxml_file_id: str
    page_image_file_id: str | None = None
    preceding_pages: list[MusicXmlBatchPage] = Field(default_factory=list)


class MusicXmlToJianpuResponse(BaseModel):
    jianpu_text: str
    text_anchors: list[TextAnchor] = Field(default_factory=list)
    text_hash: str = ""
    warnings: list[LocalizedMessage] = Field(default_factory=list)


class MusicXmlBatchConvertRequest(MusicXmlNotationOptions):
    pages: list[MusicXmlBatchPage] = Field(min_length=1)


class MusicXmlBatchPageResult(MusicXmlToJianpuResponse):
    page_id: str


class MusicXmlBatchConvertResponse(BaseModel):
    pages: list[MusicXmlBatchPageResult]


class JianpuToMusicXmlRequest(BaseModel):
    jianpu_text: str | None = None
    jianpu_file_id: str | None = None
    title: str | None = None


class JianpuToMusicXmlResponse(BaseModel):
    musicxml_text: str
    musicxml_file_id: str
