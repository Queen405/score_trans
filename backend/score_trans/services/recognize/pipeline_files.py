from __future__ import annotations

import logging
import shutil
from pathlib import Path

from ...services.overlay.overlay_service import (
    OverlayService,
)

logger = logging.getLogger(__name__)

_MUSICXML_SUFFIXES: frozenset[str] = frozenset({".musicxml", ".mxl", ".xml"})


def copy_musicxml_output(path: Path, output_dir: Path, stem: str) -> Path:
    suffix = path.suffix if path.suffix.lower() in _MUSICXML_SUFFIXES else ".musicxml"
    target = output_dir / f"{stem}{suffix}"
    if path.resolve() != target.resolve():
        shutil.copy2(path, target)
    return target


def find_omr_file(omr_output_dir: Path) -> Path | None:
    try:
        omr_files = sorted(omr_output_dir.rglob("*.omr"))
    except Exception:
        logger.exception("查找 OMR 文件失败: %s", omr_output_dir)
        return None
    return omr_files[0] if omr_files else None


def is_musicxml_input(path: Path) -> bool:
    return path.suffix.lower() in _MUSICXML_SUFFIXES


def generate_overlay(overlay_service: OverlayService, omr_dir: Path) -> Path | None:
    try:
        paths = overlay_service.generate_overlay_svgs(omr_dir)
    except Exception:
        logger.exception("生成 OMR SVG 叠加层失败: %s", omr_dir)
        return None
    return paths[0] if paths else None
