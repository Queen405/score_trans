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


def _times_candidates() -> tuple[tuple[Path, frozenset[str]], ...]:
    if sys.platform == "win32":
        return (
            (
                _WINDOWS_FONT_DIR / "times.ttf",
                frozenset({"TimesNewRomanPSMT"}),
            ),
        )
    if sys.platform == "darwin":
        names = frozenset({"TimesNewRomanPSMT", "Times-Roman"})
        return (
            (Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"), names),
            (Path("/System/Library/Fonts/Times.ttc"), names),
        )
    # Linux 优先使用与 Times 度量兼容的 Liberation Serif，找不到再试 Nimbus Roman。
    names = frozenset({"LiberationSerif-Regular", "LiberationSerif"})
    return (
        (
            Path("/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf"),
            names,
        ),
        (
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
            names,
        ),
        (
            Path("/usr/share/fonts/opentype/urw-base35/NimbusRoman-Regular.otf"),
            frozenset({"NimbusRoman-Regular"}),
        ),
    )


def load_system_times() -> TTFont | None:
    """加载系统 Times New Roman（或度量兼容的 Liberation Serif），不随包分发字体文件。"""
    for path, expected_names in _times_candidates():
        try:
            if not path.is_file():
                continue
            font = TTFont(path, lazy=True, fontNumber=0)
            if font["name"].getDebugName(6) in expected_names:
                return font
            font.close()
        except (OSError, TTLibError):
            continue
    return None
