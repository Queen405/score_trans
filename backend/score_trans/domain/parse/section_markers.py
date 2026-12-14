"""识别分谱和分页结构行，保留文档中原有的字符偏移。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from ...models.common.messages import msg
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from .notation_types import JianpuSyntaxError, _source_token, _Token, _utf16_length

_PART_MARKER_RE = re.compile(
    r"^[ \t]*//[ \t]*@part[ \t]+(?P<number>\d+)[ \t]+"
    r'name=(?P<name>"(?:\\.|[^"\\])*")(?:[ \t]+group[ \t]*=[ \t]*(?P<group>[^ \t\r\n]*))?[ \t]*\r?$',
    re.MULTILINE,
)


_PART_MARKER_START_RE = re.compile(
    r"^[ \t]*//[ \t]*@part\b.*$",
    re.MULTILINE,
)


_PAGE_MARKER_START_RE = re.compile(
    r"^[ \t]*//[ \t]*@page\b.*$",
    re.MULTILINE,
)


@dataclass(slots=True)
class _ParsedPageMarker:
    number: int
    input_file_name: str
    start: int
    end: int


def _find_page_markers(text: str) -> list[_ParsedPageMarker]:
    markers: list[_ParsedPageMarker] = []
    for match in _PAGE_MARKER_RE.finditer(text):
        number = int(match.group("number"))
        raw_name = match.group("name")
        input_file_name = ""
        if raw_name:
            try:
                parsed_name = json.loads(raw_name)
            except json.JSONDecodeError as exc:
                raise JianpuSyntaxError(
                    _source_token(text, match.start(), match.end()),
                    msg("diagnostic.pageJson"),
                ) from exc
            if not isinstance(parsed_name, str):
                raise JianpuSyntaxError(
                    _source_token(text, match.start(), match.end()),
                    msg("diagnostic.pageName"),
                )
            input_file_name = parsed_name
        markers.append(
            _ParsedPageMarker(
                number=number,
                input_file_name=input_file_name,
                start=match.start(),
                end=match.end(),
            )
        )
    return markers


def jianpu_page_spans(text: str) -> list[tuple[int, int, int]]:
    """Return (page start, body start, page end) code-point offsets in page order."""
    markers = _find_page_markers(text)
    if len(markers) != len(list(_PAGE_MARKER_START_RE.finditer(text))) or any(
        marker.number != index for index, marker in enumerate(markers, start=1)
    ):
        raise ValueError("分页标记无效或不连续")
    return [
        (
            marker.start,
            marker.end + int(text[marker.end : marker.end + 1] == "\n"),
            markers[index + 1].start if index + 1 < len(markers) else len(text),
        )
        for index, marker in enumerate(markers)
    ]


def _strip_page_marker_lines(text: str) -> str:
    # Blank marker content instead of deleting it so line numbers and UTF-16
    # offsets in the remaining text stay aligned with the original document.
    return _PAGE_MARKER_RE.sub(lambda match: " " * _utf16_length(match.group(0)), text)


def _first_invalid_marker_line(
    text: str,
    full_re: re.Pattern[str],
    start_re: re.Pattern[str],
) -> _Token:
    full_starts = {match.start() for match in full_re.finditer(text)}
    for match in start_re.finditer(text):
        if match.start() not in full_starts:
            return _source_token(text, match.start(), match.end())
    return _source_token(text, 0, 0)


_CONFIG_ONLY_LINE = re.compile(
    r"^(?:1\s*=\s*[A-Ga-g](?:bb|[#b])?"
    r"|\d+\s*/\s*\d+"
    r"|(?:title|tempo|instrument|key|time)\s*=\s*\S.*)$"
)


def _is_config_line(stripped: str) -> bool:
    """配置行不产生小节，允许出现在分谱标记之前 / 分页标记之后（页眉位置）。

    覆盖调号 `1=C`、拍号 `4/4`、以及 `title=` / `tempo=` / `instrument=`
    与已废弃的 `key=` / `time=`。注释行与空行同样视为非正文。
    """
    if not stripped or stripped.startswith("//"):
        return True
    return bool(_CONFIG_ONLY_LINE.match(stripped))


def has_music_body(text: str) -> bool:
    return any(not _is_config_line(line.strip()) for line in text.splitlines())


def first_music_page(text: str, pages: list[_ParsedPageMarker]) -> _ParsedPageMarker:
    for index, page in enumerate(pages):
        end = pages[index + 1].start if index + 1 < len(pages) else len(text)
        if has_music_body(text[page.end : end]):
            return page
    return pages[0]


def _header_title(text: str) -> str | None:
    """Return the last title directive in a page header."""
    value: str | None = None
    for raw_line in _strip_page_marker_lines(text).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        match = re.match(r"^title\s*=\s*(.*?)\s*$", line, re.IGNORECASE)
        if match and match.group(1):
            value = match.group(1)
    return value
