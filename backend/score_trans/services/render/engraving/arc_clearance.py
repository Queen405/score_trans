"""Compute clearance against the painted lower edge of a same-row slur."""

from __future__ import annotations

from .scene import BBox


def _parameter(fraction: float) -> float:
    """Invert the monotone cubic with horizontal controls at 1/4 and 3/4."""
    t = fraction
    for _ in range(4):
        t -= (t * (0.75 + t * (0.75 - 0.5 * t)) - fraction) / (0.75 + 1.5 * t * (1 - t))
    return t


def clear_slur(
    start: tuple[float, float],
    end: tuple[float, float],
    obstacles: list[BBox],
    em: float,
    inner: float,
) -> tuple[float, float]:
    """Return additional control lift and translation, both positive upwards."""
    x1, y1 = start
    x2, y2 = end
    constraints: list[tuple[float, float]] = []
    for box in obstacles:
        left, right = max(x1, box.x), min(x2, box.x + box.width)
        if left >= right or box.y >= max(y1, y2) + 0.15 * em:
            continue
        # The lower edge has a single minimum in SVG coordinates, so its
        # lowest painted point over an interval is at one of the boundaries.
        for x in (left, right):
            t = _parameter((x - x1) / (x2 - x1))
            weight = 3 * t * (1 - t)
            base = y1 + (y2 - y1) * t * t * (3 - 2 * t)
            deficit = base - weight * inner + 0.15 * em - box.y
            if deficit > 0:
                constraints.append((deficit, weight))
    if not constraints:
        return 0.0, 0.0
    # Near the tips a taller arch gains little clearance. Limit the rise
    # by both font size and span, then translate only the residual distance.
    limit = min(0.45 * em, (x2 - x1) * 0.12) * 4 / 3
    lift = min(limit, max(d / max(w, 0.4) for d, w in constraints))
    shift = max(0.0, max(d - lift * w for d, w in constraints))
    return lift, shift
