"""合并视觉转写页，保留每页独立的调拍、速度、分谱和歌词。"""

from __future__ import annotations

import re

from ....models.common.types import InstrumentProfile
from ....utils.jianpu_pages import PAGE_MARKER_RE
from .normalization import ensure_jianpu_header


def merge_page_jianpu_texts(
    page_texts: list[str],
    *,
    target_key: str = "C",
    title: str | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> str:
    """单张源图交由桌面编排页号。多张源图合并时只重排页号，保留结构行。"""
    pages = [text.strip() for text in page_texts if text.strip()] or [""]
    pages[0] = ensure_jianpu_header(
        pages[0],
        target_key=target_key,
        title=title,
        instrument_profile=instrument_profile,
    )
    if len(pages) == 1:
        return pages[0]

    number = 0

    def next_page(match: re.Match[str]) -> str:
        nonlocal number
        number += 1
        name = match["name"]
        return f"// @page {number}" + (f" name={name}" if name else "")

    result: list[str] = []
    for text in pages:
        marker = PAGE_MARKER_RE.search(text)
        if marker:
            # 页眉归本图的第一张谱页，不能落到上一张图末尾。
            prefix = text[: marker.start()].strip()
            if prefix:
                text = f"{marker[0]}\n{prefix}\n{text[marker.end() :].lstrip()}"
            result.append(PAGE_MARKER_RE.sub(next_page, text))
        else:
            number += 1
            result.append(f"// @page {number}\n{text}")
    return "\n".join(result)


def first_present(values: list[str | None]) -> str | None:
    for value in values:
        if value:
            return value
    return None
