"""Memoise row drawing so an edit only redraws the rows it actually affects.

``_draw_system`` is a pure function of its inputs: the row's measures, its
layout, the y it is drawn at, the running note index, the open-spanner state it
starts from, and a handful of flags. Same inputs therefore produce the same
nodes, the same measure boxes and the same returned note index.

So instead of patching outputs, key a cache on a signature of those inputs. A
hit is provably identical to a fresh draw; a miss simply redraws. Over-inclusive
signatures only cost cache hits, never correctness.

Measured on a 561-measure score: a note edit that keeps the note count leaves
24 of 25 rows byte-identical, so only the edited row is redrawn.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from .scene import SceneNode

#: Upper bound on cached rows, so repeated edits cannot grow memory without limit.
MAX_CACHED_ROWS = 512


@dataclass(slots=True)
class RowDraw:
    """What one ``_draw_system`` call produced.

    ``spanners_out`` is part of the result because the open-spanner state is
    threaded through every row: reusing a row without restoring it would leave
    the following row starting from the wrong tie/slur state.
    """

    nodes: list[SceneNode]
    boxes: list[Any]
    note_index_out: int
    spanners_out: list[Any]


def clone_nodes(nodes: list[SceneNode]) -> list[SceneNode]:
    """Deep copy nodes so a cache entry can never be mutated by a later render."""
    return [
        SceneNode(
            tag=node.tag,
            attrs=dict(node.attrs),
            text=node.text,
            children=clone_nodes(node.children) if node.children else [],
            ink_boxes=node.ink_boxes,
            geometry_bbox=node.geometry_bbox,
            measure_key=node.measure_key,
            glyph_text=node.glyph_text,
        )
        for node in nodes
    ]


@dataclass(slots=True)
class RenderPlanCache:
    """Row draws, row layouts and page SVGs from earlier renders.

    Keyed by input signature, so a hit is provably identical to recomputing.
    """

    rows: dict[str, RowDraw] = field(default_factory=dict)
    layouts: dict[str, Any] = field(default_factory=dict)
    page_svgs: dict[str, str] = field(default_factory=dict)
    spacings: dict[str, Any] = field(default_factory=dict)

    # 仅属于当前请求。命中的旧签名随访问移出，发布时释放剩余旧版本。
    _unused: set[str] = field(default_factory=set, repr=False)

    def fork(self) -> RenderPlanCache:
        """新请求独占写入和淘汰顺序，已完成的绘制结果仍可共享。"""
        return RenderPlanCache(
            rows=self.rows.copy(),
            layouts=self.layouts.copy(),
            page_svgs=self.page_svgs.copy(),
            spacings=self.spacings.copy(),
            _unused=self.rows.keys()
            | self.layouts.keys()
            | self.page_svgs.keys()
            | self.spacings.keys(),
        )

    def discard_unused(self) -> None:
        """只保留当前乐谱可复用的条目，不修改并发请求持有的旧计划。"""
        for store in (self.rows, self.layouts, self.page_svgs, self.spacings):
            for key in store.keys() & self._unused:
                del store[key]
        self._unused.clear()

    def get(self, signature: str) -> RowDraw | None:
        self._unused.discard(signature)
        return self.rows.get(signature)

    def put(self, signature: str, draw: RowDraw) -> None:
        self._unused.discard(signature)
        _evict(self.rows)
        self.rows[signature] = draw

    def get_spacing(self, signature: str) -> Any:
        self._unused.discard(signature)
        return self.spacings.get(signature)

    def put_spacing(self, signature: str, spacing: Any) -> None:
        self._unused.discard(signature)
        _evict(self.spacings)
        self.spacings[signature] = spacing

    def get_layout(self, signature: str) -> Any:
        self._unused.discard(signature)
        return self.layouts.get(signature)

    def put_layout(self, signature: str, layouts: Any) -> None:
        self._unused.discard(signature)
        _evict(self.layouts)
        self.layouts[signature] = layouts

    def get_page_svg(self, signature: str) -> str | None:
        self._unused.discard(signature)
        return self.page_svgs.get(signature)

    def put_page_svg(self, signature: str, svg: str) -> None:
        self._unused.discard(signature)
        _evict(self.page_svgs)
        self.page_svgs[signature] = svg


def spacing_signature(
    *,
    measures: list[Any],
    style_key: str,
    common_shortest: Any,
) -> str:
    """Signature of everything ``_spacing_profile`` reads.

    ``_spacing_profile`` returns an immutable ``MeasureSpacing``, so a cached
    result can be shared freely. Source offsets are deliberately not excluded:
    they shift for every measure after an edit, so dropping them would be a
    correctness risk for an unmeasured gain.
    """
    digest = hashlib.sha256()
    _update(digest, measures)
    _update(digest, style_key)
    _update(digest, common_shortest)
    return digest.hexdigest()[:32]


def page_signature(*, parts: tuple[Any, ...]) -> str:
    """Signature of everything that determines one page's SVG."""
    digest = hashlib.sha256()
    for part in parts:
        _update(digest, part)
    return digest.hexdigest()[:32]


def _evict(store: dict[str, Any]) -> None:
    if len(store) >= MAX_CACHED_ROWS:
        # Drop the oldest half; insertion order is a fine eviction order here.
        for key in list(store)[: len(store) // 2]:
            del store[key]


def _update(digest: "hashlib._Hash", value: Any) -> None:
    digest.update(repr(value).encode("utf-8", "replace"))
    digest.update(b"\x1f")


def layout_signature(
    *,
    measures: list[Any],
    widths: tuple[float, ...],
    part_keys: Any,
    kwargs: dict[str, Any],
) -> str:
    """Signature of everything ``_system_part_layouts`` reads."""
    digest = hashlib.sha256()
    _update(digest, measures)
    _update(digest, widths)
    _update(digest, part_keys)
    _update(digest, kwargs)
    return digest.hexdigest()[:32]


def row_signature(
    *,
    measures: list[Any],
    widths: Any,
    height: float,
    top_reserve: float,
    parts: Any,
    draw_y: float,
    note_index_in: int,
    spanners: Any,
    flags: dict[str, Any],
    part_profiles: Any,
    ending_spans: Any,
    playback_slice: Any,
) -> str:
    """Signature of everything ``_draw_system`` reads.

    Deliberately over-inclusive: including more than strictly necessary only
    reduces the hit rate, while missing an input would return stale output.
    """
    digest = hashlib.sha256()
    _update(digest, measures)
    _update(digest, widths)
    _update(digest, round(height, 6))
    _update(digest, round(top_reserve, 6))
    _update(digest, parts)
    _update(digest, round(draw_y, 6))
    _update(digest, note_index_in)
    _update(digest, spanners)
    _update(digest, flags)
    _update(digest, part_profiles)
    _update(digest, ending_spans)
    _update(digest, playback_slice)
    return digest.hexdigest()[:32]
