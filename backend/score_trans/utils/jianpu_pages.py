from __future__ import annotations

import re

PAGE_MARKER_RE = re.compile(
    r"^[ \t]*//[ \t]*@page[ \t]+(?P<number>\d+)"
    r"(?:[ \t]+name=(?P<name>\"(?:\\.|[^\"\\])*\"))?[ \t]*\r?$",
    re.MULTILINE,
)


def pages_with_jianpu_body(text: str) -> set[int]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    markers = list(PAGE_MARKER_RE.finditer(text))
    if not markers:
        return {1} if text.strip() else set()

    pages: set[int] = set()
    if text[: markers[0].start()].strip():
        pages.add(int(markers[0]["number"]))
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        if text[marker.end() : end].strip():
            pages.add(int(marker["number"]))
    return pages
