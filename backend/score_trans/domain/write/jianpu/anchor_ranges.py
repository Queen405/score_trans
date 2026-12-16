"""统一校验并去重简谱来源区间。"""

from __future__ import annotations

from dataclasses import dataclass, field

from ....models.provenance.schemas import TextAnchor


@dataclass(slots=True)
class AnchorRanges:
    items: list[TextAnchor] = field(default_factory=list)
    _seen: set[tuple[str, int, int, str]] = field(default_factory=set)

    def add(self, source_id: str, start: int, end: int, role: str) -> None:
        if start < 0 or end <= start:
            return
        key = (source_id, start, end, role)
        if key in self._seen:
            return
        self._seen.add(key)
        self.items.append(
            TextAnchor(
                source_id=source_id,
                start_utf16=start,
                end_utf16=end,
                role=role,
            )
        )
