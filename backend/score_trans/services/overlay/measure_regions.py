from __future__ import annotations

import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageOps

from ...models.correct.measure_region import MeasureRegion
from ...utils.safe_xml import safe_xml_fromstring, safe_zip_member_bytes


def read_measure_regions(path: Path) -> list[MeasureRegion]:
    """Read the first sheet displayed by OriginalPreview, including restored books."""
    with ZipFile(path) as archive:
        entry = "sheet#1/sheet#1.xml"
        binary = "sheet#1/BINARY.png"
        if entry not in archive.namelist() or binary not in archive.namelist():
            return []
        root = safe_xml_fromstring(safe_zip_member_bytes(archive, entry))
        with Image.open(BytesIO(safe_zip_member_bytes(archive, binary))) as image:
            picture = root.find("picture")
            if picture is None or image.size != (
                int(picture.get("width", "0")),
                int(picture.get("height", "0")),
            ):
                return []
            return _regions(root, ImageOps.invert(image.convert("L")))


def _staff_rows(root: ET.Element) -> list[tuple[int, int, ET.Element, ET.Element]]:
    rows = []
    for system in root.iter("system"):
        for part in system.findall("part"):
            ys = [float(p.attrib["y"]) for p in part.findall("staff/lines/line/point")]
            if ys:
                rows.append((int(min(ys)), round(max(ys)), system, part))
    return sorted(rows, key=lambda row: row[0])


def _edge(projection: list[int], start: int, limit: int, space: int) -> int:
    """Walk out from a staff, keeping ledger notes, arcs and detached marks until whitespace."""
    direction = 1 if limit > start else -1
    last = start
    for y in range(start, limit, direction):
        if projection[y]:
            last = y
        elif abs(y - last) > 2 * space:
            break
    return last + direction * min(abs(limit - last), max(2, round(space * 0.55)))


def _staff_marks(system: ET.Element, part: ET.Element) -> list[tuple[int, int, int]]:
    ids = {staff.get("id") for staff in part.findall("staff") if staff.get("id")}
    marks = []
    for symbol in system.findall(".//inters/*"):
        if symbol.get("staff") not in ids:
            continue
        bounds = symbol.find("bounds")
        if bounds is None:
            continue
        x = int(bounds.attrib["x"]) + int(bounds.attrib["w"]) // 2
        y = int(bounds.attrib["y"])
        marks.append((x, y, y + int(bounds.attrib["h"])))
    return marks


def _regions(root: ET.Element, ink: Image.Image) -> list[MeasureRegion]:
    scale = root.find("scale/interline")
    if scale is None:
        return []
    space = max(1, int(scale.attrib["main"]))
    rows = _staff_rows(root)
    result = []
    for i, (top, bottom, system, part) in enumerate(rows):
        if not 0 <= top <= bottom < ink.height:
            continue
        above = rows[i - 1][1] if i else top - 14 * space
        below = rows[i + 1][0] if i + 1 < len(rows) else bottom + 14 * space
        marks = _staff_marks(system, part)
        for stack in system.findall("stack"):
            left = max(0, int(stack.get("left", "0")) - max(1, space // 4))
            right = min(
                ink.width, int(stack.get("right", "0")) + max(1, space // 4) + 1
            )
            if right - left <= space:
                continue
            start = max(0, min(top, (above + top) // 2))
            stop = min(ink.height, max(bottom + 1, (below + bottom) // 2))
            _, projection = ink.crop((left, start, right, stop)).getprojection()
            y = start + _edge(projection, top - start, 0, space)
            end = start + _edge(projection, bottom - start, stop - start, space)
            y, end = _include_marks(
                marks, (left, right, above, below), (y, end), space, ink.height
            )
            result.append(
                MeasureRegion(
                    x=left,
                    y=y,
                    width=right - left,
                    height=end - y,
                    part_id="P" + part.get("id", ""),
                    number=stack.get("id", ""),
                )
            )
    return result


def _include_marks(
    marks: list[tuple[int, int, int]],
    bounds: tuple[int, int, int, int],
    span: tuple[int, int],
    space: int,
    height: int,
) -> tuple[int, int]:
    left, right, above, below = bounds
    y, end = span
    # Ledger notes can extend past the midpoint between parts.
    for x, first, last in marks:
        if left <= x < right and first < below and last > above:
            y = min(y, max(0, above + 1, first - space))
            end = max(end, min(height, below, last + space))
    return y, end
