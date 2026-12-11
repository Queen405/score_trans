from __future__ import annotations

from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path

from .scene import BBox


def _control_lift(height: float, drop: float) -> float:
    """Find the equal lift of the two controls for a given visible arch height."""
    if height <= 0:
        return 0.0
    if drop == 0:
        return height * 4 / 3
    # At the summit, v = 1/2 - t measured from the higher endpoint.
    # Substituting the stationary point gives a monotonic quartic on [0, 1/2].
    slope = 1 + 2 * height / drop
    v = 3 / (8 * slope)
    for _ in range(12):
        v -= (2 * v**4 - slope * v + 0.375) / (8 * v**3 - slope)
    return drop * (0.25 - v * v) / v


def note_arc(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    em: float,
    *,
    from_previous_row: bool = False,
    to_next_row: bool = False,
    bow: bool = False,
) -> tuple[str, BBox]:
    thickness = max(1.2, em * 0.09)
    if from_previous_row or to_next_row:
        height = em * 0.45
        run = height * 1.2
        if from_previous_row and to_next_row:
            top = y1 - height
            path = f"M {x1:g} {top:g} H {x2:g} v {thickness:g} H {x1:g} Z"
        elif from_previous_row:
            top = y2 - height
            corner = max(x1, x2 - run)
            control = corner + (x2 - corner) * 0.55
            path = (
                f"M {x1:g} {top:g} H {corner:g} "
                f"Q {control:g} {top:g} {x2:g} {y2:g} "
                f"Q {control:g} {top + thickness:g} {corner:g} {top + thickness:g} "
                f"H {x1:g} Z"
            )
        else:
            top = y1 - height
            corner = min(x2, x1 + run)
            control = x1 + (corner - x1) * 0.45
            path = (
                f"M {x1:g} {y1:g} Q {control:g} {top:g} {corner:g} {top:g} "
                f"H {x2:g} v {thickness:g} H {corner:g} "
                f"Q {control:g} {top + thickness:g} {x1:g} {y1:g} Z"
            )
    elif bow:
        if x1 > x2:
            x1, y1, x2, y2 = x2, y2, x1, y1
        span = x2 - x1
        rise = min(em * 0.24, span * 0.19)
        run = min(em * 0.36, span * 0.30)
        top = min(y1, y2) - rise
        inner_top = top + min(max(1.0, em * 0.055), rise * 0.45)
        left, right = x1 + run, x2 - run
        outer_left_y = y1 + (top - y1) * 0.55
        outer_right_y = y2 + (top - y2) * 0.55
        inner_left_y = y1 + (inner_top - y1) * 0.55
        inner_right_y = y2 + (inner_top - y2) * 0.55
        path = (
            f"M {x1:g} {y1:g} "
            f"C {x1:g} {outer_left_y:g} {left - 0.55 * run:g} {top:g} {left:g} {top:g} "
            f"H {right:g} "
            f"C {right + 0.55 * run:g} {top:g} {x2:g} {outer_right_y:g} {x2:g} {y2:g} "
            f"C {x2:g} {inner_right_y:g} {right + 0.55 * run:g} {inner_top:g} {right:g} {inner_top:g} "
            f"H {left:g} "
            f"C {left - 0.55 * run:g} {inner_top:g} {x1:g} {inner_left_y:g} {x1:g} {y1:g} Z"
        )
    else:
        span = abs(x2 - x1)
        ratio = min(1.0, span / (2.5 * em))
        height = 0.5 * em * ratio * (2 - ratio)
        drop = abs(y1 - y2)
        outer = _control_lift(height, drop)
        inner = _control_lift(height - thickness, drop)
        left = x1 * 0.75 + x2 * 0.25
        right = x2 * 0.75 + x1 * 0.25
        path = (
            f"M {x1:g} {y1:g} "
            f"C {left:g} {y1 - outer:g} {right:g} {y2 - outer:g} {x2:g} {y2:g} "
            f"C {right:g} {y2 - inner:g} {left:g} {y1 - inner:g} {x1:g} {y1:g} Z"
        )
    bounds = BoundsPen(None)
    parse_path(path, bounds)
    assert bounds.bounds is not None
    left, top, right, bottom = bounds.bounds
    return path, BBox(left, top, right - left, bottom - top)
