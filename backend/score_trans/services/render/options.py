from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import Decimal

from score_trans.models.common.types import MeasureNumberMode
from score_trans.models.render.layout import (
    A4LayoutRequest,
    BASE_CONTENT_SCALE_PERCENT,
    DEFAULT_ANNOTATION_SIZE_PERCENT,
    DEFAULT_BEAT_GAP_PERCENT,
    DEFAULT_BREAK_BEAMS_AT_BEAT,
    DEFAULT_CONTENT_SCALE_PERCENT,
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
    DEFAULT_RENDER_NOTE_FONT,
    DEFAULT_SHORT_NOTE_GAP_PERCENT,
    DEFAULT_SYSTEM_GAP_PERCENT,
    DEFAULT_TITLE_SIZE_PERCENT,
    DEFAULT_VOICE_GAP_PERCENT,
    MAX_ANNOTATION_SIZE_PERCENT,
    MAX_BEAT_GAP_PERCENT,
    MAX_CONTENT_SCALE_PERCENT,
    MAX_FOOTER_PROTECTION_MM,
    MAX_HEADER_GAP_MM,
    MAX_LYRIC_SIZE_PERCENT,
    MAX_MARGIN_MM,
    MAX_NOTE_SIZE_PERCENT,
    MAX_NOTE_WEIGHT,
    MAX_SHORT_NOTE_GAP_PERCENT,
    MAX_SYSTEM_GAP_PERCENT,
    MAX_TITLE_SIZE_PERCENT,
    MAX_VERTICAL_GAP_PERCENT,
    MAX_VERTICAL_GAP_PX,
    MIN_ANNOTATION_SIZE_PERCENT,
    MIN_BEAT_GAP_PERCENT,
    MIN_CONTENT_SCALE_PERCENT,
    MIN_LYRIC_SIZE_PERCENT,
    MIN_NOTE_SIZE_PERCENT,
    MIN_NOTE_WEIGHT,
    MIN_PAGE_MM,
    MIN_PART_GAP_PERCENT,
    MIN_SHORT_NOTE_GAP_PERCENT,
    MIN_SYSTEM_GAP_PERCENT,
    MIN_TITLE_SIZE_PERCENT,
    MIN_VERTICAL_GAP_PERCENT,
    VERTICAL_GAP_PX_FIELDS,
    NoteFont,
    a4_layout_key,
    round_gap_pixels,
)

from .engraving.style import (
    DEFAULT_ACCIDENTAL_FONT_SIZE,
    DEFAULT_LYRIC_FONT_SIZE,
    DEFAULT_NOTE_FONT_SIZE,
)


@dataclass(slots=True)
class RenderOptions:
    """渲染基础尺寸随出版引擎版本管理，最终输出时只应用一次整体缩放。"""

    title: str | None = None
    width: int = 800
    margin: int = 36
    font_family: str = "ScoreTransNotoSerif"
    min_measure_width: int = 150
    note_min_gap: float = 28.0
    note_font_size: float = DEFAULT_NOTE_FONT_SIZE
    accidental_font_size: float = DEFAULT_ACCIDENTAL_FONT_SIZE
    lyric_font_size: float = DEFAULT_LYRIC_FONT_SIZE
    measure_number_mode: MeasureNumberMode = "all"
    initial_measure_number: int | None = 1
    show_title: bool = True
    show_page_number: bool = True
    break_beams_at_beat: bool = DEFAULT_BREAK_BEAMS_AT_BEAT
    note_font: NoteFont = DEFAULT_RENDER_NOTE_FONT
    note_weight: int = DEFAULT_NOTE_WEIGHT


@dataclass(frozen=True, slots=True)
class A4LayoutOptions:
    content_scale_percent: int = DEFAULT_CONTENT_SCALE_PERCENT
    system_gap_percent: int = DEFAULT_SYSTEM_GAP_PERCENT
    short_note_gap_percent: int = DEFAULT_SHORT_NOTE_GAP_PERCENT
    beat_gap_percent: int = DEFAULT_BEAT_GAP_PERCENT
    break_beams_at_beat: bool = DEFAULT_BREAK_BEAMS_AT_BEAT
    measures_per_system: int = DEFAULT_MEASURES_PER_SYSTEM
    margin_top_mm: float = DEFAULT_MARGIN_TOP_MM
    margin_bottom_mm: float = DEFAULT_MARGIN_BOTTOM_MM
    margin_left_mm: float = DEFAULT_MARGIN_LEFT_MM
    margin_right_mm: float = DEFAULT_MARGIN_RIGHT_MM
    header_gap_mm: float = DEFAULT_HEADER_GAP_MM
    footer_protection_mm: float = DEFAULT_FOOTER_PROTECTION_MM
    note_size_percent: int = DEFAULT_NOTE_SIZE_PERCENT
    lyric_size_percent: int = DEFAULT_LYRIC_SIZE_PERCENT
    title_size_percent: int = DEFAULT_TITLE_SIZE_PERCENT
    annotation_size_percent: int = DEFAULT_ANNOTATION_SIZE_PERCENT
    part_gap_percent: int = DEFAULT_PART_GAP_PERCENT
    voice_gap_percent: int = DEFAULT_VOICE_GAP_PERCENT
    lyric_line_gap_percent: int = DEFAULT_LYRIC_LINE_GAP_PERCENT
    lyric_note_gap_percent: int = DEFAULT_LYRIC_NOTE_GAP_PERCENT
    balance_systems: bool = True
    page_fill_percent: int = 90
    system_gap_px: float | None = None
    part_gap_px: float | None = None
    voice_gap_px: float | None = None
    lyric_line_gap_px: float | None = None
    lyric_note_gap_px: float | None = None
    note_font: NoteFont = DEFAULT_RENDER_NOTE_FONT
    note_weight: int = DEFAULT_NOTE_WEIGHT

    @classmethod
    def from_request(cls, request: A4LayoutRequest) -> A4LayoutOptions:
        """识别、预览与正式输出共用同一份版式字段，忽略子请求里的正文与来源。"""
        return cls(
            **{
                field.name: getattr(request, f"jianpu_{field.name}")
                for field in fields(cls)
            }
        )

    def _normalize_pixels(self) -> None:
        for field in VERTICAL_GAP_PX_FIELDS:
            value = getattr(self, field)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{field} must be numeric")
            if not 0 <= value <= MAX_VERTICAL_GAP_PX:
                raise ValueError(f"{field} must be between 0 and {MAX_VERTICAL_GAP_PX}")
            object.__setattr__(self, field, round_gap_pixels(value))

    def __post_init__(self) -> None:
        self._normalize_pixels()
        ranges = (
            ("page_fill_percent", self.page_fill_percent, 50, 100),
            (
                "content_scale_percent",
                self.content_scale_percent,
                MIN_CONTENT_SCALE_PERCENT,
                MAX_CONTENT_SCALE_PERCENT,
            ),
            (
                "system_gap_percent",
                self.system_gap_percent,
                MIN_SYSTEM_GAP_PERCENT,
                MAX_SYSTEM_GAP_PERCENT,
            ),
            (
                "short_note_gap_percent",
                self.short_note_gap_percent,
                MIN_SHORT_NOTE_GAP_PERCENT,
                MAX_SHORT_NOTE_GAP_PERCENT,
            ),
            (
                "beat_gap_percent",
                self.beat_gap_percent,
                MIN_BEAT_GAP_PERCENT,
                MAX_BEAT_GAP_PERCENT,
            ),
        )
        if (
            isinstance(self.measures_per_system, bool)
            or not isinstance(self.measures_per_system, int)
            or self.measures_per_system not in (0, 3, 4, 5, 6, 7, 8)
        ):
            raise ValueError("measures_per_system must be one of 0, 3, 4, 5, 6, 7, 8")
        page_ranges = (
            ("margin_top_mm", self.margin_top_mm, MAX_MARGIN_MM),
            ("margin_bottom_mm", self.margin_bottom_mm, MAX_MARGIN_MM),
            ("margin_left_mm", self.margin_left_mm, MAX_MARGIN_MM),
            ("margin_right_mm", self.margin_right_mm, MAX_MARGIN_MM),
            ("header_gap_mm", self.header_gap_mm, MAX_HEADER_GAP_MM),
            (
                "footer_protection_mm",
                self.footer_protection_mm,
                MAX_FOOTER_PROTECTION_MM,
            ),
        )
        for field, value, maximum in page_ranges:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{field} must be numeric")
            if not MIN_PAGE_MM <= value <= maximum:
                raise ValueError(f"{field} must be between 0 and {maximum}")
        size_ranges = (
            ("note_weight", self.note_weight, MIN_NOTE_WEIGHT, MAX_NOTE_WEIGHT),
            (
                "note_size_percent",
                self.note_size_percent,
                MIN_NOTE_SIZE_PERCENT,
                MAX_NOTE_SIZE_PERCENT,
            ),
            (
                "lyric_size_percent",
                self.lyric_size_percent,
                MIN_LYRIC_SIZE_PERCENT,
                MAX_LYRIC_SIZE_PERCENT,
            ),
            (
                "title_size_percent",
                self.title_size_percent,
                MIN_TITLE_SIZE_PERCENT,
                MAX_TITLE_SIZE_PERCENT,
            ),
            (
                "annotation_size_percent",
                self.annotation_size_percent,
                MIN_ANNOTATION_SIZE_PERCENT,
                MAX_ANNOTATION_SIZE_PERCENT,
            ),
        )
        for field, value, minimum, maximum in size_ranges:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{field} must be an integer")
            if not minimum <= value <= maximum:
                raise ValueError(f"{field} must be between {minimum} and {maximum}")
        for field in (
            "part_gap_percent",
            "voice_gap_percent",
            "lyric_line_gap_percent",
            "lyric_note_gap_percent",
        ):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{field} must be an integer")
            minimum = (
                MIN_PART_GAP_PERCENT
                if field == "part_gap_percent"
                else MIN_VERTICAL_GAP_PERCENT
            )
            if not minimum <= value <= MAX_VERTICAL_GAP_PERCENT:
                raise ValueError(
                    f"{field} must be between {minimum} and {MAX_VERTICAL_GAP_PERCENT}"
                )
        for field, value, minimum, maximum in ranges:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{field} must be an integer")
            if not minimum <= value <= maximum:
                raise ValueError(f"{field} must be between {minimum} and {maximum}")

    @property
    def content_scale(self) -> float:
        return BASE_CONTENT_SCALE_PERCENT * self.content_scale_percent / 10_000

    @property
    def note_size_scale(self) -> float:
        return self.note_size_percent / 100.0

    @property
    def lyric_size_scale(self) -> float:
        return self.lyric_size_percent / 100.0

    @property
    def title_size_scale(self) -> float:
        return self.title_size_percent / 100.0

    @property
    def annotation_size_scale(self) -> float:
        return self.annotation_size_percent / 100.0

    @property
    def part_gap_scale(self) -> float:
        return self.part_gap_percent / 100.0

    @property
    def voice_gap_scale(self) -> float:
        return self.voice_gap_percent / 100.0

    @property
    def lyric_line_gap_scale(self) -> float:
        return self.lyric_line_gap_percent / 100.0

    @property
    def lyric_note_gap_scale(self) -> float:
        return self.lyric_note_gap_percent / 100.0

    @property
    def system_gap_scale(self) -> float:
        return self.system_gap_percent / 100.0

    @property
    def short_note_gap_scale(self) -> float:
        return self.short_note_gap_percent / 100.0

    @property
    def beat_gap_scale(self) -> float:
        return self.beat_gap_percent / 100.0

    @property
    def key(self) -> str:
        def gap_token(pixels: float | None, percent: int) -> str:
            return str(percent) if pixels is None else f"px{round(pixels * 100)}"

        def lyric_token(pixels: float | None, percent: int) -> str:
            # The old slider also controlled annotation lanes.
            token = gap_token(pixels, percent)
            return token if pixels is None else f"{token}~{percent}"

        return a4_layout_key(
            self.content_scale_percent,
            gap_token(self.system_gap_px, self.system_gap_percent),
            self.short_note_gap_percent,
            self.beat_gap_percent,
            self.break_beams_at_beat,
            self.measures_per_system,
            ":".join(
                _number_token(value)
                for value in (
                    self.margin_top_mm,
                    self.margin_bottom_mm,
                    self.margin_left_mm,
                    self.margin_right_mm,
                    self.header_gap_mm,
                    self.footer_protection_mm,
                    self.note_size_percent,
                    self.lyric_size_percent,
                    self.title_size_percent,
                    self.annotation_size_percent,
                )
            )
            + ":"
            + ":".join(
                (
                    gap_token(self.part_gap_px, self.part_gap_percent),
                    gap_token(self.voice_gap_px, self.voice_gap_percent),
                    lyric_token(self.lyric_line_gap_px, self.lyric_line_gap_percent),
                    lyric_token(self.lyric_note_gap_px, self.lyric_note_gap_percent),
                )
            )
            + ("" if self.balance_systems else ":precise")
            + (
                f":fill{self.page_fill_percent}"
                if self.balance_systems and self.page_fill_percent != 90
                else ""
            )
            + (
                f":font-{self.note_font}"
                if self.note_font != DEFAULT_RENDER_NOTE_FONT
                else ""
            )
            + (
                ""
                if self.note_weight == DEFAULT_NOTE_WEIGHT
                and self.note_font != "noto-serif"
                else ":note-regular"
                if self.note_weight == MIN_NOTE_WEIGHT
                else f":note-weight-{self.note_weight}"
            ),
        )


def _number_token(value: int | float) -> str:
    """保留毫米值的有效位，避免两个相邻的小数都被格式化为六位有效数字。"""
    if not value:
        return "0"
    return format(Decimal(str(value)).normalize(), "f")
