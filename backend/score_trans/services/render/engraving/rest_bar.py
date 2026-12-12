"""整小节和多小节休止共用的横杠、端线与计数。"""

from __future__ import annotations

from dataclasses import dataclass

from .geometry_types import InkBox
from .primitives import _line, _text
from .scene import SceneNode
from .style import PublicationStyle
from .text_metrics import _centered_text_box, _translated

# 相对音符基线的垂直位置，单位为当前数字字号。
_AXIS = -0.32
_CAP = 0.325
_STROKE = 0.12
_NUMBER = _AXIS - _CAP - 0.07


def rest_ink(style: PublicationStyle, count: int, half_span: float = 0.0) -> InkBox:
    """排版时预留数字和端线的空间，确定小节宽度后按实际横杠登记命中区域。"""
    size = style.note_size
    label = _centered_text_box(
        str(count), size, style.note_font_weight, font=style.note_font_face
    )
    half = half_span + size * _STROKE / 2
    bar = InkBox(-half, size * (_AXIS - _CAP), half, size * (_AXIS + _CAP))
    return bar.union(_translated(label, 0.0, size * _NUMBER))


@dataclass(frozen=True, slots=True)
class RestBar:
    center: float
    half_span: float

    @classmethod
    def fit(cls, left: float, right: float, size: float) -> RestBar:
        """按可用宽度留白，宽小节只限制两端留白，不限制横杠长度。"""
        width = max(0.0, right - left)
        gap = min(size * 0.48, width * 0.08)
        return cls((left + right) / 2, max(0.0, (width - size * _STROKE) / 2 - gap))

    def nodes(
        self, style: PublicationStyle, baseline: float, count: int
    ) -> list[SceneNode]:
        size = style.note_size
        left, right = self.center - self.half_span, self.center + self.half_span
        axis = baseline + size * _AXIS
        cap, stroke = size * _CAP, size * _STROKE
        lines = [_line("multi-rest-bar", left, axis, right, axis, 2 * stroke)]
        lines.extend(
            _line("multi-rest-cap", edge, axis - cap, edge, axis + cap, stroke)
            for edge in (left, right)
        )
        # 横杠与两端竖线在接头处相连，属于同一个图形。
        for line in lines:
            line.attrs["stroke"] = "#171717"
            line.attrs["stroke-linecap"] = "butt"
            line.attrs["data-geometry-owner"] = f"rest-bar:{self.center:g}:{axis:g}"
        label = _text(
            "multi-rest-count",
            self.center,
            baseline + size * _NUMBER,
            str(count),
            size,
            anchor="middle",
            font=style.note_font_face,
            weight=style.note_font_weight,
        )
        return [*lines, label]
