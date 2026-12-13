"""按原页保存源码位置，等整份简谱就绪后再连接逻辑声部。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from re import Match

from ...models.score import DocumentState
from .notation_types import ParsedJianpuPart
from .part_checks import _stitch_cross_page_endings
from .part_groups import resolve_part_groups
from .range_marks import finish_ranges


@dataclass(slots=True)
class PageBatch:
    state: DocumentState = field(default_factory=DocumentState)
    source_page: int = 1
    _parts: list[ParsedJianpuPart] = field(default_factory=list)
    _marked: list[ParsedJianpuPart] = field(default_factory=list)
    _markers: list[Match[str]] = field(default_factory=list)
    _sources: dict[int, str] = field(default_factory=dict)

    def add(
        self, text: str, parts: list[ParsedJianpuPart], markers: list[Match[str]]
    ) -> None:
        offset = len(self._sources)
        for part in parts:
            # 仅全谱校验使用全局索引，渲染、定位和小节编辑仍使用页内坐标。
            current = replace(
                part,
                part_index=len(self._parts),
                page_index=offset + part.page_index,
                source_page=self.source_page,
            )
            self._sources[current.page_index] = text
            self._parts.append(current)
            if markers:
                self._marked.append(current)
        self._markers.extend(markers)

    def finish(self, *, recover: bool) -> None:
        resolve_part_groups(self._marked, self._markers, recover)
        finish_ranges(self._parts, self._sources, recover)
        _stitch_cross_page_endings(self._parts)
