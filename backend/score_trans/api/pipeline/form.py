"""保留上传接口的扁平表单字段。解析后与按文件 ID 提交共用同一份选项。"""

from __future__ import annotations

from dataclasses import dataclass
from ...models.engines import Engine

from fastapi import Form

from ...models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
    PolyphonyMode,
    TargetKeyOrAuto,
)
from ...models.pipeline.schemas import PipelineOptions
from ...models.render.layout import (
    DEFAULT_BEAT_GAP_PERCENT,
    DEFAULT_CONTENT_SCALE_PERCENT,
    DEFAULT_FOOTER_PROTECTION_MM,
    DEFAULT_HEADER_GAP_MM,
    DEFAULT_LYRIC_LINE_GAP_PERCENT,
    DEFAULT_LYRIC_NOTE_GAP_PERCENT,
    DEFAULT_MARGIN_BOTTOM_MM,
    DEFAULT_MARGIN_LEFT_MM,
    DEFAULT_MARGIN_RIGHT_MM,
    DEFAULT_MARGIN_TOP_MM,
    DEFAULT_NOTE_WEIGHT,
    DEFAULT_PART_GAP_PERCENT,
    DEFAULT_RENDER_NOTE_FONT,
    DEFAULT_SHORT_NOTE_GAP_PERCENT,
    DEFAULT_SYSTEM_GAP_PERCENT,
    DEFAULT_VOICE_GAP_PERCENT,
    MAX_BEAT_GAP_PERCENT,
    MAX_CONTENT_SCALE_PERCENT,
    MAX_NOTE_WEIGHT,
    MAX_SHORT_NOTE_GAP_PERCENT,
    MAX_SYSTEM_GAP_PERCENT,
    MAX_VERTICAL_GAP_PX,
    MIN_BEAT_GAP_PERCENT,
    MIN_CONTENT_SCALE_PERCENT,
    MIN_NOTE_WEIGHT,
    MIN_SHORT_NOTE_GAP_PERCENT,
    MIN_SYSTEM_GAP_PERCENT,
    MeasuresPerSystem,
    NoteFont,
)


@dataclass(slots=True)
class PipelineForm:
    omr_engine: Engine | None = Form(None)
    target_key: TargetKeyOrAuto = Form("C")
    accidental_mode: AccidentalMode = Form("auto")
    instrument_profile: InstrumentProfile = Form("general")
    polyphony_mode: PolyphonyMode = Form("auto")
    measure_number_mode: MeasureNumberMode = Form("all")
    jianpu_content_scale_percent: int = Form(
        DEFAULT_CONTENT_SCALE_PERCENT,
        ge=MIN_CONTENT_SCALE_PERCENT,
        le=MAX_CONTENT_SCALE_PERCENT,
    )
    jianpu_system_gap_percent: int = Form(
        DEFAULT_SYSTEM_GAP_PERCENT, ge=MIN_SYSTEM_GAP_PERCENT, le=MAX_SYSTEM_GAP_PERCENT
    )
    jianpu_short_note_gap_percent: int = Form(
        DEFAULT_SHORT_NOTE_GAP_PERCENT,
        ge=MIN_SHORT_NOTE_GAP_PERCENT,
        le=MAX_SHORT_NOTE_GAP_PERCENT,
    )
    jianpu_beat_gap_percent: int = Form(
        DEFAULT_BEAT_GAP_PERCENT, ge=MIN_BEAT_GAP_PERCENT, le=MAX_BEAT_GAP_PERCENT
    )
    jianpu_break_beams_at_beat: bool = Form(True)
    jianpu_measures_per_system: MeasuresPerSystem = Form(0)
    jianpu_balance_systems: bool = Form(True)
    jianpu_page_fill_percent: int = Form(90, ge=50, le=100)
    jianpu_margin_top_mm: float = Form(DEFAULT_MARGIN_TOP_MM, ge=0, le=50)
    jianpu_margin_bottom_mm: float = Form(DEFAULT_MARGIN_BOTTOM_MM, ge=0, le=50)
    jianpu_margin_left_mm: float = Form(DEFAULT_MARGIN_LEFT_MM, ge=0, le=50)
    jianpu_margin_right_mm: float = Form(DEFAULT_MARGIN_RIGHT_MM, ge=0, le=50)
    jianpu_header_gap_mm: float = Form(DEFAULT_HEADER_GAP_MM, ge=0, le=30)
    jianpu_footer_protection_mm: float = Form(DEFAULT_FOOTER_PROTECTION_MM, ge=0, le=30)
    jianpu_note_font: NoteFont = Form(DEFAULT_RENDER_NOTE_FONT)
    jianpu_note_weight: int = Form(
        DEFAULT_NOTE_WEIGHT, ge=MIN_NOTE_WEIGHT, le=MAX_NOTE_WEIGHT
    )
    jianpu_note_size_percent: int = Form(100, ge=70, le=140)
    jianpu_lyric_size_percent: int = Form(100, ge=60, le=150)
    jianpu_title_size_percent: int = Form(100, ge=60, le=160)
    jianpu_annotation_size_percent: int = Form(100, ge=60, le=150)
    jianpu_part_gap_percent: int = Form(DEFAULT_PART_GAP_PERCENT, ge=0, le=200)
    jianpu_voice_gap_percent: int = Form(DEFAULT_VOICE_GAP_PERCENT, ge=50, le=200)
    jianpu_lyric_line_gap_percent: int = Form(
        DEFAULT_LYRIC_LINE_GAP_PERCENT, ge=50, le=200
    )
    jianpu_lyric_note_gap_percent: int = Form(
        DEFAULT_LYRIC_NOTE_GAP_PERCENT, ge=50, le=200
    )
    jianpu_system_gap_px: float | None = Form(None, ge=0, le=MAX_VERTICAL_GAP_PX)
    jianpu_part_gap_px: float | None = Form(None, ge=0, le=MAX_VERTICAL_GAP_PX)
    jianpu_voice_gap_px: float | None = Form(None, ge=0, le=MAX_VERTICAL_GAP_PX)
    jianpu_lyric_line_gap_px: float | None = Form(None, ge=0, le=MAX_VERTICAL_GAP_PX)
    jianpu_lyric_note_gap_px: float | None = Form(None, ge=0, le=MAX_VERTICAL_GAP_PX)
    title: str | None = Form(None)

    def options(self) -> PipelineOptions:
        return PipelineOptions.model_validate(self, from_attributes=True)
