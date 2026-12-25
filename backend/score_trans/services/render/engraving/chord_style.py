"""参考出版简谱的和弦文字分段排版（Times 衬线、上标后缀、音乐升降号）。"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import TYPE_CHECKING

from ....models.score import Event, JianpuPitch
from .fonts import FontFace, font_registry
from .primitives import _text
from .geometry_types import InkBox
from .scene import BBox, PublicationScene, SceneNode
from .style import PublicationStyle

if TYPE_CHECKING:
    from .layout_types import _Cell

_SUP_SCALE = 0.75
_SUP_LIFT = 0.24
_ACC_HEIGHT_RATIO = 0.80
_SUP_ACC_HEIGHT_RATIO = 0.80
_CAP_TO_DIGIT = 0.95

_ROOT_RE = re.compile(r"^([A-G])((?:##|bb|#|b|♯|♭)?)")
_ACC_CHARS = "#b♯♭"
_DIGITS = "0123456789"


@dataclass(frozen=True, slots=True)
class _RawSeg:
    text: str
    kind: str  # base | sup | acc_base | acc_sup


@dataclass(frozen=True, slots=True)
class PlacedChordSeg:
    text: str
    glyph: str
    font: FontFace
    size: float
    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class ChordTextGeometry:
    advance: float
    left: float
    top: float
    width: float
    height: float
    segments: tuple[PlacedChordSeg, ...]

    @property
    def bottom(self) -> float:
        return self.top + self.height


def chord_font_face() -> FontFace:
    return "times" if font_registry().has_face("times") else "text"


def _smufl_glyph(acc_char: str) -> str:
    return "" if acc_char == "♯" else ""


def _acc_char(ch: str) -> str:
    if ch == "#":
        return "♯"
    if ch == "b":
        return "♭"
    return ch


def _append_raw(raw: list[_RawSeg], text: str, kind: str) -> None:
    if not text:
        return
    if kind in {"base", "sup"} and raw and raw[-1].kind == kind:
        prev = raw[-1]
        raw[-1] = _RawSeg(prev.text + text, kind)
    else:
        raw.append(_RawSeg(text, kind))


def _append_acc_run(raw: list[_RawSeg], run: str, kind: str) -> None:
    for ch in run:
        _append_raw(raw, _acc_char(ch), kind)


def _suffix_raw(raw: list[_RawSeg], suffix: str) -> None:
    i = 0
    while i < len(suffix):
        ch = suffix[i]
        if ch in _DIGITS:
            j = i + 1
            while j < len(suffix) and suffix[j] in _DIGITS:
                j += 1
            _append_raw(raw, suffix[i:j], "sup")
            i = j
            continue
        if ch in _ACC_CHARS:
            in_sup = bool(raw and raw[-1].kind == "sup") or (
                i + 1 < len(suffix) and suffix[i + 1] in _DIGITS
            )
            _append_raw(raw, _acc_char(ch), "acc_sup" if in_sup else "acc_base")
            i += 1
            continue
        j = i + 1
        while (
            j < len(suffix) and suffix[j] not in _DIGITS and suffix[j] not in _ACC_CHARS
        ):
            j += 1
        _append_raw(raw, suffix[i:j], "base")
        i = j


def _label_raw_parts(text: str) -> list[_RawSeg]:
    slash = text.rfind("/")
    head, bass = (text[:slash], text[slash + 1 :]) if slash >= 0 else (text, "")
    raw: list[_RawSeg] = []
    root = _ROOT_RE.match(head)
    if root is not None:
        _append_raw(raw, root.group(1), "base")
        _append_acc_run(raw, root.group(2), "acc_base")
        _suffix_raw(raw, head[root.end() :])
    else:
        _suffix_raw(raw, head)
    if bass or slash >= 0:
        _append_raw(raw, "/", "base")
        bass_root = _ROOT_RE.match(bass)
        if bass_root is not None:
            _append_raw(raw, bass_root.group(1), "base")
            _append_acc_run(raw, bass_root.group(2), "acc_base")
            _suffix_raw(raw, bass[bass_root.end() :])
        else:
            _suffix_raw(raw, bass)
    return raw or [_RawSeg(text, "base")]


def chord_base_size(style: PublicationStyle) -> float:
    registry = font_registry()
    face = chord_font_face()
    _, dt, _, db = registry.ink_bounds(
        "5", style.note_size, style.note_font_weight, font=style.note_font_face
    )
    digit_h = db - dt
    _, ct, _, cb = registry.ink_bounds("D", 1.0, 400, font=face)
    cap_em = cb - ct
    return digit_h * _CAP_TO_DIGIT / cap_em if cap_em > 0 else style.note_size


def _acc_geometry(
    display_ch: str, ref_size: float, base_dy: float, cursor_x: float, *, sup: bool
) -> tuple[PlacedChordSeg, tuple[float, float, float, float], float]:
    registry = font_registry()
    glyph = _smufl_glyph(display_ch)
    ratio = _SUP_ACC_HEIGHT_RATIO if sup else _ACC_HEIGHT_RATIO
    _, t1, _, b1 = registry.ink_bounds(glyph, 1.0, 400, font="music")
    h_em = max(1e-6, b1 - t1)
    size = ratio * ref_size / h_em
    il, it, ir, ib = registry.ink_bounds(glyph, size, 400, font="music")
    left_gap = 0.0 if sup else 0.01 * ref_size
    right_track = 0.0
    ink_left_x = cursor_x + left_gap
    ox = ink_left_x - il
    oy = (
        base_dy - ib
    )  # ink bottom sits right on its segment baseline (measured ref rule)
    box = (ink_left_x, oy + it, ink_left_x + (ir - il), base_dy)
    advance_end = ink_left_x + (ir - il) + right_track
    seg = PlacedChordSeg(display_ch, glyph, "music", size, ox, oy)
    return seg, box, advance_end


def layout_chord_text(text: str, style: PublicationStyle) -> ChordTextGeometry:
    registry = font_registry()
    face = chord_font_face()
    base_size = chord_base_size(style)
    sup_size = base_size * _SUP_SCALE
    cursor_x = 0.0
    left, top, right, bottom = float("inf"), float("inf"), float("-inf"), float("-inf")
    placed: list[PlacedChordSeg] = []

    def union_box(box: tuple[float, float, float, float]) -> None:
        nonlocal left, top, right, bottom
        left, top = min(left, box[0]), min(top, box[1])
        right, bottom = max(right, box[2]), max(bottom, box[3])

    for raw in _label_raw_parts(text):
        if raw.kind.startswith("acc"):
            sup = raw.kind == "acc_sup"
            ref_size = sup_size if sup else base_size
            base_dy = -_SUP_LIFT * base_size if sup else 0.0
            seg, box, cursor_x = _acc_geometry(
                raw.text, ref_size, base_dy, cursor_x, sup=sup
            )
            placed.append(seg)
            union_box(box)
            continue
        size = base_size if raw.kind == "base" else sup_size
        dy = 0.0 if raw.kind == "base" else -_SUP_LIFT * base_size
        advance = registry.measure(raw.text, size, 400, font=face)
        il, it, ir, ib = registry.ink_bounds(raw.text, size, 400, font=face)
        placed.append(PlacedChordSeg(raw.text, raw.text, face, size, cursor_x, dy))
        union_box((cursor_x + il, dy + it, cursor_x + ir, dy + ib))
        cursor_x += advance

    if left == float("inf"):
        left = top = right = bottom = 0.0
    return ChordTextGeometry(
        cursor_x, left, top, right - left, bottom - top, tuple(placed)
    )


def chord_lane1_baseline_rel(style: PublicationStyle) -> float:
    """lane 1 基线相对 text_y 的固定偏移（整行统一，参照出版谱离八度点约 2 倍数字高的净空）。"""
    from .pitch_layout import pitch_layouts

    probe = Event(
        kind="note",
        duration=Fraction(1),
        pitches=[JianpuPitch(degree=5, octave=1)],
    )
    pls = pitch_layouts(probe, style)
    note_box = pls[0].note_box
    digit_h = note_box.bottom - note_box.top
    dot_top_rel_note = (
        min(b.top for b in pls[0].octave_boxes) if pls[0].octave_boxes else note_box.top
    )
    dot_top_rel_y = style.event_baseline + dot_top_rel_note
    return dot_top_rel_y - 2.0 * digit_h


def chord_lane_step(style: PublicationStyle) -> float:
    return 1.22 * chord_base_size(style)


def chord_top_above_lane1_baseline(style: PublicationStyle, lane_count: int) -> float:
    """lane 1 基线到最高一层和弦墨迹顶的向上距离。"""
    base_size = chord_base_size(style)
    sup_size = base_size * _SUP_SCALE
    registry = font_registry()
    face = chord_font_face()
    sup_top = (
        max(-registry.ink_bounds(d, sup_size, 400, font=face)[1] for d in "0123456789")
        + _SUP_LIFT * base_size
    )
    acc_top = max(
        _ACC_HEIGHT_RATIO * base_size,
        _SUP_LIFT * base_size + _SUP_ACC_HEIGHT_RATIO * sup_size,
    )
    single_top = max(sup_top, acc_top, 0.72 * base_size)
    return single_top + max(0, lane_count - 1) * chord_lane_step(style)


def chord_part_lanes(cells: list[_Cell], part_index: int) -> list[int]:
    lanes: set[int] = set()
    for cell in cells:
        if part_index >= len(cell.measures):
            continue
        measure = cell.measures[part_index]
        if measure is None:
            continue
        for block in measure.text_blocks:
            if block.role == "chord" and block.bbox is None and block.text.strip():
                lanes.add(block.direction_lane or 1)
    return sorted(lanes)


def chord_measure_bbox(
    geometry: ChordTextGeometry, center_x: float, baseline_y: float
) -> BBox:
    origin_x = center_x - geometry.advance / 2
    return BBox(
        origin_x + geometry.left,
        baseline_y + geometry.top,
        geometry.width,
        geometry.height,
    )


def draw_chord_label(
    scene: PublicationScene,
    text: str,
    bbox: BBox,
    style: PublicationStyle,
    content_start: float,
    content_end: float,
) -> None:
    geometry = layout_chord_text(text, style)
    origin_x = bbox.x - geometry.left
    baseline_y = bbox.y - geometry.top
    children = [
        _text(
            "chord-seg",
            origin_x + seg.dx,
            baseline_y + seg.dy,
            seg.text,
            seg.size,
            anchor="start",
            weight=400,
            font=seg.font,
            glyph_text=seg.glyph,
        )
        for seg in geometry.segments
    ]
    node = SceneNode(
        "g",
        {
            "class": "chord-symbol",
            "fill": "#181818",
            "data-bbox": bbox.as_data(),
            "data-content-start": content_start,
            "data-content-end": content_end,
            "aria-label": text,
        },
        children=children,
    )
    scene.add(node)


def chord_spacing_box(text: str, rank: int, style: PublicationStyle) -> InkBox:
    """横向间距约束盒：相对音符基线的垂直带与相对 advance 中心的水平墨迹边界。"""
    geometry = layout_chord_text(text, style)
    base_rel = chord_lane1_baseline_rel(style) - rank * chord_lane_step(style)
    top_rel_note = base_rel - style.event_baseline + geometry.top
    bottom_rel_note = base_rel - style.event_baseline + geometry.bottom
    half = geometry.advance / 2
    pad = 0.07 * chord_base_size(style)
    return InkBox(
        geometry.left - half - pad,
        top_rel_note,
        geometry.left + geometry.width - half + pad,
        bottom_rel_note,
    )
