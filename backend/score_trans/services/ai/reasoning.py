from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

_THINK_TAG = re.compile(r"</?think>", re.IGNORECASE)
_THINK_TAGS = ("<think>", "</think>")
_THINK_SEPARATOR = re.compile(r"\r?\n\r?\n")
_PARTIAL_SEPARATOR = {"\r", "\n", "\r\n", "\n\r", "\r\n\r"}


def answer_only_chunks(chunks: Iterable[str]) -> Iterator[str]:
    """Stream the answer while suppressing thinking blocks across chunk boundaries."""
    pending = ""
    depth = 0
    skip_separator = False
    for chunk in chunks:
        text = pending + chunk
        pending = ""
        while text:
            if skip_separator:
                if text in _PARTIAL_SEPARATOR:
                    pending = text
                    break
                separator = _THINK_SEPARATOR.match(text)
                if separator:
                    text = text[separator.end() :]
                skip_separator = False

            tag = _THINK_TAG.search(text)
            if tag:
                if not depth and tag.start():
                    yield text[: tag.start()]
                if tag.group().startswith("</"):
                    depth = max(0, depth - 1)
                    skip_separator = depth == 0
                else:
                    depth += 1
                text = text[tag.end() :]
                continue

            possible_tag = text.rfind("<")
            if possible_tag >= 0:
                suffix = text[possible_tag:]
                if any(marker.startswith(suffix.lower()) for marker in _THINK_TAGS):
                    pending = suffix
                    text = text[:possible_tag]
            if not depth and text:
                yield text
            break
    if not depth and pending:
        yield pending
