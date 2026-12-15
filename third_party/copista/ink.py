"""Extract colored ink from page-space Copista detections."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from PIL import Image

GREEN = (0, 137, 68, 255)
BLUE = (19, 37, 195, 255)
PURPLE = (150, 30, 141, 255)
ORANGE = (211, 97, 0, 255)
Box = tuple[int, int, int, int]
Mark = tuple[int, str, list[float], float]
INK = re.compile(b"[^\x00]+")
THRESHOLD = [255 if i < 185 else 0 for i in range(256)]


def color(name: str) -> tuple[int, ...]:
    family = name.partition("_")[0]
    if family in {"clef", "barLine", "meterSig", "grpSym", "ending", "repeatMark"}:
        return BLUE
    if family in {"bTrem", "fTrem"}:
        return ORANGE
    if family in {
        "note",
        "beam",
        "flag",
        "dots",
        "curve",
        "rest",
        "mRest",
        "multiRest",
    }:
        return GREEN
    return PURPLE


def stems(page: Image.Image, box: Box) -> Iterable[Box]:
    """Only extend along continuous dark columns touching a notehead."""
    x, y, r, b = box
    mid = (y + b) // 2
    h = b - y
    radius = max(1, h // 5)
    pixels = page.load()
    for edge, step in ((x, 1), (r, -1)):
        for col in range(max(0, edge - radius), min(page.width, edge + radius + 1)):
            end = mid
            while 0 <= end < page.height and pixels[col, end] < 185:
                end += step
                if abs(end - mid) > 6 * h:
                    break
            if 1.6 * h < abs(end - mid) <= 6 * h:
                last = end - step
                yield col, min(mid, last), col + 1, max(mid, last) + 1


def hit_path(mask: Image.Image, x: int, y: int) -> str:
    """Coalesce identical scanlines so long spans leave their interior clickable."""
    data = mask.tobytes()
    width = mask.width
    paths = []
    start = 0
    while start < mask.height:
        row = data[start * width : (start + 1) * width]
        end = start + 1
        while end < mask.height and data[end * width : (end + 1) * width] == row:
            end += 1
        for run in INK.finditer(row):
            size = run.end() - run.start()
            paths.append(
                f"M{x + run.start()} {y + start}h{size}v{end - start}h{-size}Z"
            )
        start = end
    return "".join(paths)


def isolate_curve(mask: Image.Image) -> Image.Image:
    """Keep long connected strokes and discard isolated digits inside an arc."""
    width, height = mask.size
    if width < 32 or width * height > 250_000:
        return mask
    pending = bytearray(mask.tobytes())
    kept = bytearray(len(pending))
    for start in range(len(pending)):
        if not pending[start]:
            continue
        pending[start] = 0
        component = [start]
        left = right = start % width
        for pos in component:
            y, x = divmod(pos, width)
            left, right = min(left, x), max(right, x)
            for row in range(max(0, y - 1), min(height, y + 2)):
                offset = row * width
                for col in range(max(0, x - 1), min(width, x + 2)):
                    if pending[offset + col]:
                        pending[offset + col] = 0
                        component.append(offset + col)
        if right - left >= width / 6:
            for pos in component:
                kept[pos] = 255
    return Image.frombytes("L", mask.size, bytes(kept)) if any(kept) else mask


def ink_mask(page: Image.Image, box: Box, name: str) -> Image.Image:
    mask = page.crop(box).point(THRESHOLD)
    x, y, r, b = box
    # Suppress horizontal staff lines extending past both sides of a symbol.
    if x >= 5 and r + 5 <= page.width and name not in {"beam", "flag"}:
        pixels = page.load()
        for row in range(y, b):
            if all(
                pixels[col, row] < 185 for col in (x - 5, x - 3, x - 1, r, r + 2, r + 4)
            ):
                if row == 0 or row + 1 == page.height:
                    continue
                for col in range(x, r):
                    if pixels[col, row - 1] >= 185 and pixels[col, row + 1] >= 185:
                        mask.putpixel((col - x, row - y), 0)
    return isolate_curve(mask) if name == "curve" else mask


def render(
    page: Image.Image,
    marks: Iterable[Mark],
    path: Path,
    mapped: dict[int, str] | None = None,
    candidates: Iterable[Mark] = (),
) -> list[dict]:
    canvas = Image.new("RGBA", page.size)
    inspections = []
    # Small marks win at intersections, both in the image and in the hit layer.
    for index, name, coords, score in sorted(marks, key=_area, reverse=True):
        if name == "measure":
            continue
        left, top, right, bottom = map(round, coords)
        x, y = max(0, left), max(0, top)
        r, b = min(page.width, right + 1), min(page.height, bottom + 1)
        if x >= r or y >= b:
            continue
        box = x, y, r, b
        mask = ink_mask(page, box, name)
        canvas.paste(color(name), box, mask)
        if name.startswith("note_") and name not in {"note_whole", "note_breve"}:
            for stem in stems(page, box):
                canvas.paste(GREEN, stem)
        if mapped is None or not mask.getbbox():
            continue
        if index in mapped:
            mapped[index] = hit_path(mask, x, y)
        else:
            inspections.append(
                dict(
                    source_id=f"s1:mark{index}",
                    inter_id=index,
                    shape=name,
                    grade=score,
                    hit_path=hit_path(mask, x, y),
                    bounds=dict(x=x, y=y, width=r - x, height=b - y),
                )
            )
    # Only unused ink is available for read-only detections.
    for index, name, coords, score in candidates:
        if name == "measure":
            continue
        x, y, r, b = map(round, coords)
        x, y, r, b = (
            max(0, x),
            max(0, y),
            min(page.width, r + 1),
            min(page.height, b + 1),
        )
        if x >= r or y >= b:
            continue
        box = x, y, r, b
        mask = ink_mask(page, box, name)
        mask.paste(0, (0, 0, r - x, b - y), canvas.crop(box).getchannel("A"))
        if mask.getbbox():
            canvas.paste(ORANGE, box, mask)
            inspections.append(
                dict(
                    source_id=f"s1:weak{index}",
                    inter_id=index,
                    shape=name,
                    grade=score,
                    low_confidence=True,
                    hit_path=hit_path(mask, x, y),
                    bounds=dict(x=x, y=y, width=r - x, height=b - y),
                )
            )
    canvas.save(path, compress_level=1)
    return inspections


def _area(mark: Mark) -> float:
    x, y, r, b = mark[2]
    return (r - x) * (b - y)
