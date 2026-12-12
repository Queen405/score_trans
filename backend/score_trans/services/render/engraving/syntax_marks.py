"""绘制容错预览中的小节错误标记，保留定位用的原始几何。"""

from __future__ import annotations

from typing import Literal

from .primitives import _text, _text_width
from .scene import PublicationScene, SceneNode
from .style import PublicationStyle


def _draw_syntax_error_mark(
    scene: PublicationScene,
    style: PublicationStyle,
    message: str,
    x: float,
    top: float,
    bottom: float,
    width: float,
    *,
    over_content: bool = False,
) -> None:
    """Outline a recovered measure and label why its content is missing.

    A fully dropped measure is empty, so its label can sit in the middle of the
    box. A dangling marker (for example a slide with no target note) is
    attached to a measure whose notes still render; there the box gets no fill
    and the label moves just above the staff so the notes stay readable.
    """
    inset = 1.5
    label_size = min(style.annotation_size * 1.2, max(10.0, width / 4.0))
    if over_content:
        label_size = min(label_size, 11.5)
        label_x = x + width - 2.0
        label_y = top - 3.0
        label_anchor: Literal["middle", "end"] = "end"
    else:
        label_x = x + width / 2
        label_y = (top + bottom) / 2 + label_size * 0.35
        label_anchor = "middle"
    label_width = _text_width("语法错误", label_size)
    label_pad_x = 4.0
    label_bg_x = (
        label_x - label_width - label_pad_x
        if label_anchor == "end"
        else label_x - label_width / 2 - label_pad_x
    )
    group = SceneNode(
        "g",
        {
            "class": "syntax-error-mark",
            "role": "img",
            "aria-label": f"语法错误：{message}",
            "data-syntax-error": "1",
            "data-syntax-error-over-content": "1" if over_content else "0",
        },
        children=[
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-box",
                    "x": x + inset,
                    "y": top + inset,
                    "width": max(1.0, width - inset * 2),
                    "height": max(1.0, bottom - top - inset * 2),
                    "rx": 3,
                    "fill": "none" if over_content else "#fecaca",
                    "fill-opacity": 0.0 if over_content else 0.35,
                    "stroke": "#dc2626",
                    "stroke-width": 1.2,
                    "stroke-dasharray": "5 3",
                },
            ),
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-label-bg",
                    "x": label_bg_x,
                    "y": label_y - label_size * 1.05,
                    "width": label_width + label_pad_x * 2,
                    "height": label_size * 1.35,
                    "rx": 3,
                    "fill": "#ffffff",
                    "fill-opacity": 0.88,
                },
            ),
            _text(
                "syntax-error-label",
                label_x,
                label_y,
                "语法错误",
                label_size,
                anchor=label_anchor,
                attrs={"fill": "#b91c1c"},
            ),
        ],
    )
    scene.add(group)
