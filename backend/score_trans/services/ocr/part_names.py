"""从 Audiveris 各谱系提取分谱名，一页只发一张单列图。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from ...domain.score.instrument_positions import PartPosition, located_names
from ...domain.score.part_names import name_attachment, part_name_attachments
from ...models.common.messages import msg
from ...models.tasks.entities import ProgressCallback, report_progress
from ...models.provenance.schemas import SourceTextAttachment
from ...models.score import JianpuScore
from ...utils.safe_xml import safe_xml_fromstring, safe_zip_member_bytes
from .core import OCRProvider
from .core.utils import is_deepseek_ocr_model
from .providers import OpenAICompatibleOCRProvider, create_configured_ocr_provider

logger = logging.getLogger(__name__)


def _part_center(part: ET.Element) -> tuple[float, float]:
    staves = part.findall("staff")
    left = min(float(s.attrib["left"]) for s in staves)
    lines = [
        float(p.attrib["y"]) for s in staves for p in s.findall("lines/line/point[1]")
    ]
    return left, (min(lines) + max(lines)) / 2


def _systems(omr: Path) -> list[list[PartPosition]]:
    if omr.suffix == ".json":
        return _copista_systems(omr)
    with ZipFile(omr) as archive:
        data = safe_zip_member_bytes(archive, "sheet#1/sheet#1.xml")
    root = safe_xml_fromstring(data, source=omr.name)
    picture = root.find("picture")
    if picture is None:
        return []
    width, height = int(picture.attrib["width"]), int(picture.attrib["height"])
    systems = []
    for system in root.iter("system"):
        row = []
        for part in system.findall("part"):
            x, y = _part_center(part)
            row.append(
                PartPosition(
                    "P" + part.attrib["id"],
                    x * 1000 / width,
                    y * 1000 / height,
                    len(part.findall("staff")),
                )
            )
        if row:
            systems.append(row)
    return systems


def _crop(
    image: Image.Image, positions: list[tuple[int, int]], i: int
) -> Image.Image | None:
    x, y = positions[i]
    gap = min(
        y - positions[i - 1][1] if i else 120,
        positions[i + 1][1] - y if i + 1 < len(positions) else 120,
    )
    margin = int(gap * 0.47)
    left = int(image.width * 0.025)
    if margin < 1 or not left + 12 < x <= image.width or not 0 < y < image.height:
        return None
    bottom = (
        y + margin if i + 1 < len(positions) else y - margin + int(2 * margin * 0.76)
    )
    tile = image.crop(
        (left, max(0, y - margin), x - 12, min(image.height, bottom))
    ).convert("L")
    box = tile.point(lambda value: 255 if value < 140 else 0).getbbox()
    if not box:
        return None
    tile = tile.crop(box)
    scale = min(578 / tile.width, 87 / tile.height, 3.5)
    return tile.resize(
        (max(1, round(tile.width * scale)), max(1, round(tile.height * scale))),
        Image.Resampling.LANCZOS,
    )


def _strip(image: Image.Image, parts: list[PartPosition]) -> bytes:
    positions = [
        (round(p.left * image.width / 1000), round(p.center * image.height / 1000))
        for p in parts
    ]
    strip = Image.new("RGB", (600, 100 * len(parts)), "white")
    for i in range(len(parts)):
        tile = _crop(image, positions, i)
        if tile is not None:
            strip.paste(
                tile, ((600 - tile.width) // 2, 100 * i + (100 - tile.height) // 2)
            )
    if strip.getextrema()[0][0] == 255:
        return b""
    buf = BytesIO()
    strip.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def supplement_page(
    source: Path,
    omr: Path | None,
    scores: list[JianpuScore],
    provider: OCRProvider | None,
    progress: ProgressCallback | None,
) -> list[SourceTextAttachment]:
    """五线谱已经识别成功，整页文字和分谱名分别容错。"""
    report_progress(progress, "ocr", 60, msg("progress.ocr"))
    try:
        provider = provider or create_configured_ocr_provider()
        blocks = provider.recognize(source)
        for score in scores:
            score.text_blocks.extend(blocks)
    except (InterruptedError, MemoryError):
        raise
    except Exception as exc:
        logger.warning("跳过原谱文字识别 (%s)", type(exc).__name__)
    names = _recognize_part_names(source, omr, scores, provider)
    report_progress(progress, "ocr_done", 65, msg("progress.ocrDone"))
    return names


def _enabled(provider: OpenAICompatibleOCRProvider) -> bool:
    return bool(
        provider.api_key
        and not provider.dry_run
        and provider.supports_plain_ocr
        and is_deepseek_ocr_model(provider.model)
    )


def _missing_strip(
    image: Image.Image, systems: list[list[PartPosition]], missing: set[str]
) -> tuple[bytes, list[str]]:
    row = max(
        systems,
        key=lambda row: sum(p.staves for p in row if p.pid in missing),
        default=[],
    )
    parts = [p for p in row if p.pid in missing]
    return (_strip(image, parts) if parts else b""), [p.pid for p in parts]


def _recognize_part_names(
    source: Path,
    omr: Path | None,
    scores: list[JianpuScore],
    provider: OCRProvider | None,
) -> list[SourceTextAttachment]:
    if not omr or not isinstance(provider, OpenAICompatibleOCRProvider):
        return []
    if not _enabled(provider):
        return []
    ids = list(dict.fromkeys(s.musicxml_part_id for s in scores if s.musicxml_part_id))
    if not 1 <= len(ids) <= 100:
        return []
    result: list[SourceTextAttachment] = []
    try:
        systems = _systems(omr)
        with Image.open(source) as image:
            names = located_names(systems, scores[0].text_blocks, image.size)
            result = [name_attachment(pid, names[pid]) for pid in ids if pid in names]
            jpeg, targets = _missing_strip(image, systems, set(ids) - names.keys())
        if jpeg:
            result.extend(
                part_name_attachments(provider.recognize_document(jpeg), targets)
            )
    except (InterruptedError, MemoryError):
        raise
    except Exception as exc:
        logger.warning("跳过分谱名识别 (%s)", type(exc).__name__)
    return result


def _copista_systems(omr: Path) -> list[list[PartPosition]]:
    from ..correct.entity_service import load_source_map

    groups: dict[int, dict[str, list[tuple[float, float]]]] = {}
    for system, pid, left, center in load_source_map(omr).positions:
        groups.setdefault(system, {}).setdefault(pid, []).append((left, center))
    return [
        [
            PartPosition(
                pid,
                min(x for x, _ in pts),
                sum(y for _, y in pts) / len(pts),
                len(pts),
            )
            for pid, pts in row.items()
        ]
        for row in groups.values()
    ]
