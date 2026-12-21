"""同一输入可导出多个乐章。按乐章序号合并，并保持各声部对齐。"""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from ...domain.omr.locations import MovementLocations, source_locations
from ...domain.omr.movements import merge_movements
from ...domain.omr.systems import ParallelSystem, parallel_prefixes
from ...domain.xml_utils import _local_name, _namespace
from ...models.common.errors import ExternalToolError
from ...models.provenance.schemas import SourceMap
from ...utils.safe_xml import UnsafeXmlError, safe_xml_fromstring, safe_zip_member_bytes
from ..files.musicxml import read_musicxml_text

logger = logging.getLogger(__name__)

_MOVEMENT_STEM_PATTERN = re.compile(
    r"^(?P<base>.+)\.mvt(?P<number>\d+)$", re.IGNORECASE
)


def _select_musicxml_output(output_dir: Path, input_file: Path) -> Path:
    candidates = (
        sorted(output_dir.rglob("*.musicxml"))
        + sorted(output_dir.rglob("*.mxl"))
        + sorted(output_dir.rglob("*.xml"))
    )
    if not candidates:
        raise ExternalToolError("Audiveris 已执行，但没有找到 MusicXML 输出文件。")
    movement_group = _select_movement_group(candidates, input_file.stem)
    if movement_group is not None and len(movement_group) > 1:
        base_name, movements = movement_group
        merged_path = movements[0].parent / f"{base_name}.musicxml"
        _merge_movement_musicxml(movements, merged_path)
        return merged_path
    return candidates[0]


def _select_movement_group(
    candidates: list[Path], input_stem: str
) -> tuple[str, list[Path]] | None:
    groups: dict[tuple[Path, str], dict[int, Path]] = {}
    for candidate in candidates:
        match = _MOVEMENT_STEM_PATTERN.fullmatch(candidate.stem)
        if match is None:
            continue
        key = (candidate.parent, match.group("base"))
        number = int(match.group("number"))
        groups.setdefault(key, {}).setdefault(number, candidate)

    if not groups:
        return None

    matching_input = [
        (key, movements)
        for key, movements in groups.items()
        if key[1].casefold() == input_stem.casefold()
    ]
    choices = matching_input or list(groups.items())
    (_parent, base_name), indexed_movements = max(
        choices,
        key=lambda item: (
            len(item[1]),
            item[0][1].casefold(),
            str(item[0][0]).casefold(),
        ),
    )
    return base_name, [
        indexed_movements[number] for number in sorted(indexed_movements)
    ]


def _merge_movement_musicxml(movements: list[Path], output_path: Path) -> None:
    try:
        roots = [
            safe_xml_fromstring(
                read_musicxml_text(movement),
                source=movement.name,
            )
            for movement in movements
        ]
    except (
        BadZipFile,
        ET.ParseError,
        KeyError,
        OSError,
        StopIteration,
        UnicodeError,
        UnsafeXmlError,
    ) as exc:
        raise ExternalToolError(f"无法读取 Audiveris 乐章输出：{exc}") from exc

    for movement, root in zip(movements, roots, strict=True):
        if _local_name(root.tag) != "score-partwise":
            raise ExternalToolError(
                f"Audiveris 乐章输出格式不受支持：{movement.name} 不是 score-partwise。"
            )

    parallel = _parallel_systems(output_path.with_suffix(".omr"), len(roots))
    original = source_locations(roots)
    merged_root, warnings = merge_movements(roots, parallel)
    for warning in warnings:
        logger.warning(
            "%s %s", warning.key, warning.params, extra={"localized": warning}
        )
    _write_merged(merged_root, output_path)
    _update_locations(
        output_path.parent / "score-link-map.json",
        MovementLocations.resolve(merged_root, original),
    )


def _update_locations(path: Path, locations: MovementLocations) -> None:
    """处理本次识别的临时映射，映射不完整时不影响可用的 MusicXML。"""
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        SourceMap.model_validate(data)
    except (ValueError, OSError):
        logger.info("识别映射无法读取。")
        return
    for sheet in data["sheets"]:
        for item in sheet["elements"] + sheet.get("glyphs", []):
            locations.relink(item)
    path.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


def _parallel_systems(book: Path, count: int) -> dict[int, ParallelSystem]:
    """OMR 只提供几何证据。缺少证据时按独立片段保留，不丢弃可用的 MusicXML。"""
    if not book.is_file():
        return {}
    try:
        with ZipFile(book) as archive:
            data = safe_zip_member_bytes(archive, "sheet#1/sheet#1.xml")
        return parallel_prefixes(safe_xml_fromstring(data, source=book.name), count)
    except (BadZipFile, KeyError, ValueError, OSError, ET.ParseError):
        logger.info("无法读取该页的谱表位置，保留各片段。")
        return {}


def _write_merged(merged_root: ET.Element, output_path: Path) -> None:
    namespace = _namespace(merged_root.tag)
    if namespace:
        ET.register_namespace("", namespace)
    ET.indent(merged_root, space="  ")
    ET.ElementTree(merged_root).write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )
