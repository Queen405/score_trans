"""系统 Arial 需核对字体名称，避免把同名文件当作指定字重。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError

_WINDOWS_FONT_DIR = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
_MAC_ARIAL_DIRS = (
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
)


def _arial_paths(bold: bool) -> tuple[Path, ...]:
    if sys.platform == "win32":
        return (_WINDOWS_FONT_DIR / ("arialbd.ttf" if bold else "arial.ttf"),)
    if sys.platform == "darwin":
        filename = "Arial Bold.ttf" if bold else "Arial.ttf"
        return tuple(directory / filename for directory in _MAC_ARIAL_DIRS)
    return ()


def load_system_arial(*, bold: bool) -> TTFont | None:
    expected = "Arial-BoldMT" if bold else "ArialMT"
    for path in _arial_paths(bold):
        try:
            if not path.is_file():
                continue
            font = TTFont(path, lazy=True)
            if font["name"].getDebugName(6) == expected:
                return font
            font.close()
        except (OSError, TTLibError):
            continue
    return None
