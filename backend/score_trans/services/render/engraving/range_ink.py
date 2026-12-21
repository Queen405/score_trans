"""Use the same vertical reserves when measuring a row and painting its signs."""

from __future__ import annotations
from fractions import Fraction
from dataclasses import replace
from ....models.score import Measure, RangeSegment
from .layout_types import TextLayout, _PitchOverrides
from .geometry import measure_event_ink
from .pitch_offsets import _event_pitch_override
from .tuplets import _tuplet_reserve
from .visual_events import _visual_events
from .primitives import _line, _text
from .scene import BBox, PublicationScene
from .style import PublicationStyle


def _upper_range_top(
    measure: Measure,
    y: float,
    style: PublicationStyle,
    overrides: _PitchOverrides | None,
) -> float:
    """Keep adjacent spans level above the highest note, arc and bracket in the bar."""
    default = y - style.note_size * 0.95
    if not any(seg.above for seg in measure.ranges):
        return default
    events = _visual_events(measure)
    highest = min(
        (
            measure_event_ink(
                e, style, pitch_rows=_event_pitch_override(overrides, e)
            ).top
            for e in events
        ),
        default=0.0,
    )
    bracket = max((_tuplet_reserve(e, style) for e in events), default=0.0)
    arc = (
        style.slur_height
        if any(e.slur_start or e.slur_stop or e.tie_start or e.tie_stop for e in events)
        else 0.0
    )
    ceiling = y + style.event_baseline + highest - bracket - arc
    return min(default, ceiling - style.event_clearance - style.note_size * 0.65)


def range_layouts(
    measure: Measure,
    left: float,
    right: float,
    upper_top: float,
    bottom: float,
    positions: dict[Fraction, float],
    style: PublicationStyle,
) -> list[TextLayout]:
    layouts = []
    for index, seg in enumerate(measure.ranges):
        size = style.note_size
        stack = sum(
            other.above == seg.above and other.start < seg.end and other.end > seg.start
            for other in measure.ranges[:index]
        )
        height = size * 0.65
        top = (
            upper_top - stack * height
            if seg.above
            else bottom + size * 0.15 + stack * height
        )
        start = left if seg.progress else positions.get(seg.start, left) - size * 0.22
        end = right if seg.finish < 1 else positions.get(seg.end, right) - size * 0.26
        start = max(left, min(start, right - size * 0.5))
        end = min(right, max(start + size * 0.5, end))
        layouts.append(
            TextLayout(
                seg.sign,
                BBox(start, top, end - start, height),
                "range",
                index,
                size * 0.46,
            )
        )
    return layouts


def _stroke(
    scene: PublicationScene, name: str, x: float, y: float, end: float, base: float
) -> None:
    node = _line(name, x, y, end, base, 1.35)
    node.attrs["stroke"] = "#171717"
    scene.add(node)


class RowRanges:
    """Collect only multi-measure signs, separately for each part of one system."""

    def __init__(self) -> None:
        self.pieces: list[tuple[TextLayout, RangeSegment]] = []
        self.open: dict[tuple[int, str, bool], int] = {}

    def add(
        self, scene: PublicationScene, layout: TextLayout, seg: RangeSegment
    ) -> None:
        if seg.progress == 0 and seg.finish == 1:
            draw_range(scene, layout, seg)
            return
        key = (seg.lane, seg.sign, seg.above)
        index = self.open.pop(key, None)
        if (
            index is not None
            and seg.progress
            and self.pieces[index][1].finish == seg.progress
        ):
            prior, first = self.pieces[index]
            a, b = prior.bbox, layout.bbox
            y = min(a.y, b.y) if seg.above else max(a.y, b.y)
            span = BBox(a.x, y, b.x + b.width - a.x, a.height)
            self.pieces[index] = (
                replace(prior, bbox=span),
                replace(first, finish=seg.finish),
            )
        else:
            index = len(self.pieces)
            self.pieces.append((layout, seg))
        if seg.finish < 1:
            self.open[key] = index

    def draw(self, scene: PublicationScene) -> None:
        for layout, segment in self.pieces:
            draw_range(scene, layout, segment)


def draw_range(scene: PublicationScene, layout: TextLayout, seg: RangeSegment) -> None:
    start = len(scene.nodes)
    _draw_range_shape(scene, layout, seg)
    ids = list(dict.fromkeys([*seg.source_ids, *seg.end_source_ids]))
    if ids:
        scene.register_sources(ids, layout.bbox)
        for node in scene.nodes[start:]:
            node.attrs["data-source-ids"] = " ".join(ids)
            node.attrs["data-source-role"] = (
                "wedge" if seg.sign in ("<", ">") else "octave-shift"
            )


def _draw_range_shape(
    scene: PublicationScene, layout: TextLayout, seg: RangeSegment
) -> None:
    box = layout.bbox
    x, end = box.x, box.x + box.width
    y = box.y + box.height * 0.5
    if seg.sign in ("<", ">"):
        a, b = float(seg.progress), float(seg.finish)
        if seg.sign == ">":
            a, b = 1 - a, 1 - b
        for side in (-1, 1):
            k = side * box.height * 0.32
            _stroke(scene, "dynamic-wedge", x, y + a * k, end, y + b * k)
        return
    if seg.progress == 0:
        label = {"8+": "8va", "8-": "8vb", "15+": "15ma", "15-": "15mb"}[seg.sign]
        scene.add(
            _text(
                "annotation",
                x,
                y + layout.font_size * 0.34,
                label,
                layout.font_size,
                anchor="start",
            )
        )
        x += layout.font_size * (2.7 if len(label) == 4 else 1.9)
    while x < end:
        _stroke(scene, "octave-line", x, y, min(x + 6, end), y)
        x += 10
    if seg.finish == 1:
        _stroke(
            scene,
            "octave-hook",
            end,
            y,
            end,
            y + box.height * (0.45 if seg.above else -0.45),
        )


def lyric_links(
    scene: PublicationScene,
    layouts: list[TextLayout],
    measure: Measure,
    positions: dict[Fraction, float],
    right: float,
) -> None:
    for i, item in enumerate(layouts):
        if item.role != "lyric":
            continue
        box = item.bbox
        start = box.x + box.width + 3
        following = next(
            (
                other
                for other in layouts[i + 1 :]
                if other.role == "lyric" and other.verse == item.verse
            ),
            None,
        )
        limit = following.bbox.x - 3 if following else right
        if item.hyphen and limit > start:
            mid = (start + limit) * 0.5
            half = min((limit - start) * 0.45, item.font_size * 0.16)
            _stroke(
                scene,
                "lyric-hyphen",
                mid - half,
                box.y + box.height * 0.6,
                mid + half,
                box.y + box.height * 0.6,
            )
        if item.start is None:
            continue
        onsets = []
        for event in measure.events:
            t = event.start or Fraction()
            if not item.start < t < item.until or event.voice not in (None, "1"):
                continue
            if event.kind == "rest":
                break
            if t in positions:
                onsets.append(positions[t])
        if onsets:
            end = min(limit, max(onsets) + item.font_size * 0.3)
            if end > start:
                _stroke(
                    scene,
                    "lyric-extend",
                    start,
                    box.y + box.height,
                    end,
                    box.y + box.height,
                )
