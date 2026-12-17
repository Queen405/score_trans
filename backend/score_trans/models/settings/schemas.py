from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from score_trans.models.common.types import (
    AccidentalMode,
    MeasureNumberMode,
    PolyphonyMode,
    ReviewEffort,
    TargetKeyOrAuto,
)
from score_trans.models.render.layout import (
    DEFAULT_ANNOTATION_SIZE_PERCENT,
    DEFAULT_BEAT_GAP_PERCENT,
    DEFAULT_CONTENT_SCALE_PERCENT,
    DEFAULT_DESKTOP_NOTE_FONT,
    DEFAULT_FOOTER_PROTECTION_MM,
    DEFAULT_HEADER_GAP_MM,
    DEFAULT_LYRIC_LINE_GAP_PERCENT,
    DEFAULT_LYRIC_NOTE_GAP_PERCENT,
    DEFAULT_LYRIC_SIZE_PERCENT,
    DEFAULT_MARGIN_BOTTOM_MM,
    DEFAULT_MARGIN_LEFT_MM,
    DEFAULT_MARGIN_RIGHT_MM,
    DEFAULT_MARGIN_TOP_MM,
    DEFAULT_MEASURES_PER_SYSTEM,
    DEFAULT_NOTE_SIZE_PERCENT,
    DEFAULT_NOTE_WEIGHT,
    DEFAULT_PART_GAP_PERCENT,
    DEFAULT_SHORT_NOTE_GAP_PERCENT,
    DEFAULT_SYSTEM_GAP_PERCENT,
    DEFAULT_TITLE_SIZE_PERCENT,
    DEFAULT_VOICE_GAP_PERCENT,
    MAX_BEAT_GAP_PERCENT,
    MAX_CONTENT_SCALE_PERCENT,
    MAX_SHORT_NOTE_GAP_PERCENT,
    MAX_SYSTEM_GAP_PERCENT,
    MIN_BEAT_GAP_PERCENT,
    MIN_CONTENT_SCALE_PERCENT,
    MIN_PART_GAP_PERCENT,
    MIN_SHORT_NOTE_GAP_PERCENT,
    MIN_SYSTEM_GAP_PERCENT,
    A4VerticalGapRequest,
    MeasuresPerSystem,
    NoteFont,
    NoteWeight,
)

from .config import (
    DEFAULT_OMR_MAX_PARALLEL_PAGES,
    MAX_OMR_PARALLEL_PAGES,
    MIN_OMR_PARALLEL_PAGES,
)

OmrMaxParallelPages = Annotated[
    int, Field(strict=True, ge=MIN_OMR_PARALLEL_PAGES, le=MAX_OMR_PARALLEL_PAGES)
]


class LlmProviderOption(BaseModel):
    id: str
    label: str
    provider: str
    base_url: str
    model: str
    description: str = ""


class SettingsResponse(A4VerticalGapRequest):
    audiveris_path: str
    java_home: str
    audiveris_max_heap: str = "3g"
    omr_max_parallel_pages: OmrMaxParallelPages = DEFAULT_OMR_MAX_PARALLEL_PAGES
    audiveris_max_pixel_count: str = "20000000"
    audiveris_scan_extra_candidates: bool = True
    audiveris_step_timeout_seconds: int = Field(default=120, ge=1, le=2_147_483_647)
    audiveris_binarization_threshold: int = 0
    pdf_upload_dpi: int = 0
    copista_confidence: int = Field(default=5, ge=1, le=50)
    copista_candidate_floor: float = Field(default=1.0, ge=0.1, le=49.9)
    copista_candidates: bool = False
    copista_attention: bool = False
    audiveris_auto_upscale: bool = True
    audiveris_min_image_edge: int = 2500
    data_dir: str
    cache_dir: str
    work_dir: str
    target_key: TargetKeyOrAuto = "auto"
    accidental_mode: AccidentalMode = "auto"
    polyphony_mode: PolyphonyMode = "auto"
    measure_number_mode: MeasureNumberMode = "row_start"
    ai_review_enabled: bool = True
    ai_review_thinking: bool = True
    ai_review_effort: ReviewEffort = "high"
    ai_review_concurrency: int = Field(default=1, ge=1, le=4, strict=True)
    jianpu_syntax_highlight: bool = True
    jianpu_measure_duration_check: bool = True
    jianpu_auto_transpose: bool = True
    jianpu_content_scale_percent: int = DEFAULT_CONTENT_SCALE_PERCENT
    jianpu_system_gap_percent: int = DEFAULT_SYSTEM_GAP_PERCENT
    jianpu_short_note_gap_percent: int = DEFAULT_SHORT_NOTE_GAP_PERCENT
    jianpu_beat_gap_percent: int = DEFAULT_BEAT_GAP_PERCENT
    jianpu_balance_systems: bool = True
    jianpu_page_fill_percent: int = Field(default=90, ge=50, le=100)
    jianpu_break_beams_at_beat: bool = True
    jianpu_measures_per_system: MeasuresPerSystem = DEFAULT_MEASURES_PER_SYSTEM
    jianpu_margin_top_mm: float = DEFAULT_MARGIN_TOP_MM
    jianpu_margin_bottom_mm: float = DEFAULT_MARGIN_BOTTOM_MM
    jianpu_margin_left_mm: float = DEFAULT_MARGIN_LEFT_MM
    jianpu_margin_right_mm: float = DEFAULT_MARGIN_RIGHT_MM
    jianpu_header_gap_mm: float = DEFAULT_HEADER_GAP_MM
    jianpu_footer_protection_mm: float = DEFAULT_FOOTER_PROTECTION_MM
    jianpu_note_font: NoteFont = DEFAULT_DESKTOP_NOTE_FONT
    jianpu_note_weight: NoteWeight = DEFAULT_NOTE_WEIGHT
    jianpu_note_size_percent: int = DEFAULT_NOTE_SIZE_PERCENT
    jianpu_lyric_size_percent: int = DEFAULT_LYRIC_SIZE_PERCENT
    jianpu_title_size_percent: int = DEFAULT_TITLE_SIZE_PERCENT
    jianpu_annotation_size_percent: int = DEFAULT_ANNOTATION_SIZE_PERCENT
    jianpu_part_gap_percent: int = DEFAULT_PART_GAP_PERCENT
    jianpu_voice_gap_percent: int = DEFAULT_VOICE_GAP_PERCENT
    jianpu_lyric_line_gap_percent: int = DEFAULT_LYRIC_LINE_GAP_PERCENT
    jianpu_lyric_note_gap_percent: int = DEFAULT_LYRIC_NOTE_GAP_PERCENT
    enable_omr_ocr: bool = False
    output_dir: str = ""
    ocr_provider: str
    ocr_provider_options: list[LlmProviderOption] = Field(default_factory=list)
    ocr_api_key_set: bool = False
    ocr_api_key: str = ""
    ocr_base_url: str
    ocr_model: str
    ai_provider: str
    ai_provider_options: list[LlmProviderOption] = Field(default_factory=list)
    ai_api_key_set: bool = False
    ai_api_key: str = ""
    ai_base_url: str
    ai_model: str
    assistant_provider: str
    assistant_provider_options: list[LlmProviderOption] = Field(default_factory=list)
    assistant_api_key_set: bool = False
    assistant_api_key: str = ""
    assistant_base_url: str
    assistant_model: str


class SettingsUpdateRequest(A4VerticalGapRequest):
    audiveris_path: str | None = None
    java_home: str | None = None
    audiveris_max_heap: Literal["1g", "2g", "3g", "4g"] | None = None
    omr_max_parallel_pages: OmrMaxParallelPages | None = None
    audiveris_max_pixel_count: str | None = None
    audiveris_scan_extra_candidates: bool | None = None
    audiveris_step_timeout_seconds: int | None = Field(
        default=None, ge=1, le=2_147_483_647
    )
    audiveris_binarization_threshold: int | None = Field(default=None, ge=0, le=254)
    pdf_upload_dpi: int | None = Field(default=None, ge=0, le=600)
    copista_confidence: Annotated[int, Field(ge=1, le=50, strict=True)] | None = None
    copista_candidate_floor: (
        Annotated[float, Field(ge=0.1, le=49.9, multiple_of=0.1, strict=True)] | None
    ) = None
    copista_candidates: bool | None = None
    copista_attention: bool | None = None
    audiveris_auto_upscale: bool | None = None
    audiveris_min_image_edge: int | None = Field(default=None, ge=0, le=10000)
    output_dir: str | None = None
    target_key: TargetKeyOrAuto | None = None
    accidental_mode: AccidentalMode | None = None
    polyphony_mode: PolyphonyMode | None = None
    measure_number_mode: MeasureNumberMode | None = None
    ai_review_enabled: bool | None = None
    ai_review_thinking: bool | None = None
    ai_review_effort: ReviewEffort | None = None
    ai_review_concurrency: int | None = Field(default=None, ge=1, le=4, strict=True)
    jianpu_syntax_highlight: bool | None = None
    jianpu_measure_duration_check: bool | None = None
    jianpu_auto_transpose: bool | None = None
    jianpu_content_scale_percent: int | None = Field(
        default=None,
        ge=MIN_CONTENT_SCALE_PERCENT,
        le=MAX_CONTENT_SCALE_PERCENT,
    )
    jianpu_system_gap_percent: int | None = Field(
        default=None,
        ge=MIN_SYSTEM_GAP_PERCENT,
        le=MAX_SYSTEM_GAP_PERCENT,
    )
    jianpu_short_note_gap_percent: int | None = Field(
        default=None,
        ge=MIN_SHORT_NOTE_GAP_PERCENT,
        le=MAX_SHORT_NOTE_GAP_PERCENT,
    )
    jianpu_beat_gap_percent: int | None = Field(
        default=None,
        ge=MIN_BEAT_GAP_PERCENT,
        le=MAX_BEAT_GAP_PERCENT,
    )
    jianpu_balance_systems: bool | None = None
    jianpu_page_fill_percent: int | None = Field(default=None, ge=50, le=100)
    jianpu_break_beams_at_beat: bool | None = None
    jianpu_measures_per_system: MeasuresPerSystem | None = None
    jianpu_margin_top_mm: float | None = Field(default=None, ge=0, le=50)
    jianpu_margin_bottom_mm: float | None = Field(default=None, ge=0, le=50)
    jianpu_margin_left_mm: float | None = Field(default=None, ge=0, le=50)
    jianpu_margin_right_mm: float | None = Field(default=None, ge=0, le=50)
    jianpu_header_gap_mm: float | None = Field(default=None, ge=0, le=30)
    jianpu_footer_protection_mm: float | None = Field(default=None, ge=0, le=30)
    jianpu_note_font: NoteFont | None = None
    jianpu_note_weight: NoteWeight | None = None
    jianpu_note_size_percent: int | None = Field(default=None, ge=70, le=140)
    jianpu_lyric_size_percent: int | None = Field(default=None, ge=60, le=150)
    jianpu_title_size_percent: int | None = Field(default=None, ge=60, le=160)
    jianpu_annotation_size_percent: int | None = Field(default=None, ge=60, le=150)
    jianpu_part_gap_percent: int | None = Field(
        default=None, ge=MIN_PART_GAP_PERCENT, le=200
    )
    jianpu_voice_gap_percent: int | None = Field(default=None, ge=50, le=200)
    jianpu_lyric_line_gap_percent: int | None = Field(default=None, ge=50, le=200)
    jianpu_lyric_note_gap_percent: int | None = Field(default=None, ge=50, le=200)
    enable_omr_ocr: bool | None = None
    work_dir: str | None = None
    ocr_provider: str | None = None
    ocr_api_key: str | None = None
    ocr_base_url: str | None = Field(default=None, max_length=2048)
    ocr_model: str | None = Field(default=None, max_length=256)
    ai_provider: str | None = None
    ai_api_key: str | None = None
    ai_base_url: str | None = Field(default=None, max_length=2048)
    ai_model: str | None = Field(default=None, max_length=256)
    assistant_provider: str | None = None
    assistant_api_key: str | None = None
    assistant_base_url: str | None = Field(default=None, max_length=2048)
    assistant_model: str | None = Field(default=None, max_length=256)

    @field_validator("pdf_upload_dpi")
    @classmethod
    def validate_pdf_upload_dpi(cls, value: int | None) -> int | None:
        if value is not None and value != 0 and value < 72:
            raise ValueError("PDF DPI 必须为 0（自动）或 72–600")
        return value

    @field_validator(
        "ocr_base_url",
        "ai_base_url",
        "assistant_base_url",
        mode="before",
    )
    @classmethod
    def validate_provider_base_url(cls, value: object) -> object:
        if value is None or not isinstance(value, str):
            return value
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            raise ValueError("provider base URL must not be empty")
        try:
            parsed = urlsplit(cleaned)
            _ = parsed.port
        except ValueError as exc:
            raise ValueError("provider base URL is invalid") from exc
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("provider base URL must use HTTP or HTTPS")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("provider base URL must not contain credentials")
        return cleaned

    @field_validator("ocr_model", "ai_model", "assistant_model", mode="before")
    @classmethod
    def validate_provider_model(cls, value: object) -> object:
        if value is None or not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("provider model must not be empty")
        return cleaned


class CacheSizeResponse(BaseModel):
    cache_size_bytes: int = Field(ge=0)


class CacheCleanupResponse(BaseModel):
    cache_dir: str
    before_bytes: int
    after_bytes: int
    freed_bytes: int
    removed_items: int
    preserved_uploads: int
