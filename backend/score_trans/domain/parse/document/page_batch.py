"""按每个输入页的原文位置收集分谱。全谱、分批请求和光标预览共享声部及跨页记号。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from re import Match

from ....models.score import DocumentState
from ...score.part_alignment import TrackKey, score_page_keys
from ..notation_types import ParsedJianpuPart
from .part_checks import _iter_page_part_groups
from .part_groups import resolve_part_groups
from ..syntax.range_marks import finish_ranges


@dataclass(slots=True)
class DocumentTracks:
    """先对齐分谱头，再连接已解析的正文，支持预览仅加载部分小节。"""

    parts: list[ParsedJianpuPart]
    sources: dict[int, str]
    keys: list[TrackKey]
    recover: bool

    def finish(self) -> None:
        chains: dict[TrackKey, list[ParsedJianpuPart]] = {}
        for part, key in zip(self.parts, self.keys, strict=True):
            chains.setdefault(key, []).append(part)
        for chain in chains.values():
            finish_ranges(chain, self.sources, self.recover)
            _stitch_chain(chain)


@dataclass(slots=True)
class PageBatch:
    state: DocumentState = field(default_factory=DocumentState)
    source_page: int | None = None
    _parts: list[ParsedJianpuPart] = field(default_factory=list)
    _marked: list[ParsedJianpuPart] = field(default_factory=list)
    _markers: list[Match[str]] = field(default_factory=list)
    _sources: dict[int, str] = field(default_factory=dict)

    def add(
        self, text: str, parts: list[ParsedJianpuPart], markers: list[Match[str] | None]
    ) -> None:
        offset = max(self._sources, default=-1) + 1
        for part, marker in zip(parts, markers or [None] * len(parts), strict=True):
            if self.source_page is not None:
                # 分批请求的渲染和定位仍使用页内坐标。只给跨页解析的视图分配全局编号。
                part = replace(
                    part,
                    part_index=len(self._parts),
                    page_index=offset + part.page_index,
                    source_page=self.source_page,
                )
            self._sources[part.page_index] = text
            self._parts.append(part)
            if marker is not None:
                self._marked.append(part)
                self._markers.append(marker)

    def align(self, *, recover: bool) -> DocumentTracks:
        resolve_part_groups(self._marked, self._markers, recover)
        pages = [
            [p.score for p in page] for _, page in _iter_page_part_groups(self._parts)
        ]
        keys = [key for row in score_page_keys(pages) for key in row]
        return DocumentTracks(self._parts, self._sources, keys, recover)


def _stitch_chain(chain: list[ParsedJianpuPart]) -> None:
    open_number: str | None = None
    previous_page = -2
    for part in chain:
        measures = part.score.measures
        if (
            part.page_index == previous_page + 1
            and measures
            and measures[0].ending_start == open_number
        ):
            measures[0].ending_start = None
        else:
            open_number = None
        for measure in measures:
            open_number = measure.ending_start or measure.ending_resume or open_number
            if (
                measure.ending_stop is not None
                or measure.ending_discontinue is not None
            ):
                open_number = None
        previous_page = part.page_index
