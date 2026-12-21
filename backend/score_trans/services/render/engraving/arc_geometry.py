from __future__ import annotations

from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path

from .arc_clearance import clear_slur
from .scene import BBox


TIE_BOW_RISE_RATIO = 0.36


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
    start: tuple[float, float],
    end: tuple[float, float],
    em: float,
    *,
    from_previous_row: bool = False,
    to_next_row: bool = False,
    bow: bool = False,
    obstacles: list[BBox] | None = None,
) -> tuple[str, BBox]:
    if bow:
        path = _tie_bow(*start, *end, em, from_previous_row, to_next_row)
    elif from_previous_row or to_next_row:
        path = _continued_slur(start, end, em, from_previous_row, to_next_row)
    else:
        path = _slur_curve(start, end, em, obstacles)
    bounds = BoundsPen(None)
    parse_path(path, bounds)
    assert bounds.bounds is not None
    left, top, right, bottom = bounds.bounds
    return path, BBox(left, top, right - left, bottom - top)


def _continued_slur(
    start: tuple[float, float],
    end: tuple[float, float],
    em: float,
    from_previous_row: bool,
    to_next_row: bool,
) -> str:
    x1, y1 = start
    x2, y2 = end
    thickness = max(1.2, em * 0.09)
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
    return path


def _slur_curve(
    start: tuple[float, float],
    end: tuple[float, float],
    em: float,
    obstacles: list[BBox] | None,
) -> str:
    x1, y1 = start
    x2, y2 = end
    thickness = max(1.2, em * 0.09)
    span = abs(x2 - x1)
    ratio = min(1.0, span / (2.5 * em))
    height = 0.5 * em * ratio * (2 - ratio)
    drop = abs(y1 - y2)
    outer = _control_lift(height, drop)
    inner = _control_lift(height - thickness, drop)
    if obstacles:
        lift, shift = clear_slur((x1, y1), (x2, y2), obstacles, em, inner)
        outer += lift
        inner += lift
        y1 -= shift
        y2 -= shift
    left = x1 * 0.75 + x2 * 0.25
    right = x2 * 0.75 + x1 * 0.25
    path = (
        f"M {x1:g} {y1:g} "
        f"C {left:g} {y1 - outer:g} {right:g} {y2 - outer:g} {x2:g} {y2:g} "
        f"C {right:g} {y2 - inner:g} {left:g} {y1 - inner:g} {x1:g} {y1:g} Z"
    )
    return path


def _tie_bow(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    em: float,
    open_left: bool,
    open_right: bool,
) -> str:
    if x1 > x2:
        x1, y1, x2, y2 = x2, y2, x1, y1
        open_left, open_right = open_right, open_left
    span = x2 - x1
    continues = open_left or open_right
    preferred_rise = em * TIE_BOW_RISE_RATIO
    rise = preferred_rise if continues else min(preferred_rise, span * 0.28)
    # Match the slope and tangent of jpFun's cross-row bend while retaining
    # the same horizontal plateau for a complete bow.
    run = min(rise * 1.2, span * (0.80 if continues else 0.30))
    anchor_y = y1 if open_right else y2 if open_left else min(y1, y2)
    top = anchor_y - rise
    inner_top = top + min(max(1.0, em * 0.07), rise * 0.45)
    left = x1 if open_left else x1 + run
    right = x2 if open_right else x2 - run
    left_control = x1 + 0.45 * run
    right_control = x2 - 0.45 * run

    if open_left:
        begin, finish = f"M {x1:g} {top:g}", "Z"
    else:
        begin = f"M {x1:g} {y1:g} Q {left_control:g} {top:g} {left:g} {top:g}"
        finish = f"Q {left_control:g} {inner_top:g} {x1:g} {y1:g} Z"
    if open_right:
        turn = f"V {inner_top:g}"
    else:
        turn = (
            f"Q {right_control:g} {top:g} {x2:g} {y2:g} "
            f"Q {right_control:g} {inner_top:g} {right:g} {inner_top:g}"
        )
    return f"{begin} H {right:g} {turn} H {left:g} {finish}"
