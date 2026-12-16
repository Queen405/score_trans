from __future__ import annotations
import re


_STAFF_SUFFIX = re.compile(r"\s*\(\s*staff\s*(\d+)\s*\)\s*$", re.I)


_GRAND_STAFF_NAMES = frozenset(
    {
        "piano",
        "grand piano",
        "钢琴",
        "organ",
        "管风琴",
        "accordion",
        "手风琴",
        "harp",
        "竖琴",
        "扬琴",
    }
)


def split_staff_name(name: str) -> tuple[str, str | None]:
    """Separate the existing staff suffix from the part's displayed name."""
    match = _STAFF_SUFFIX.search(name)
    return (name[: match.start()].strip(), match[1]) if match else (name, None)


def is_grand_staff_name(name: str) -> bool:
    label, _ = split_staff_name(name)
    return " ".join(label.casefold().split()) in _GRAND_STAFF_NAMES
