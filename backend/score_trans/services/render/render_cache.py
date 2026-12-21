"""Process-level cache for whole-batch A4 renders.

Two levels of reuse:

* **Exact hit** - the document and layout are unchanged, so the previously
  rendered pages are returned directly.
* **Incremental** - the document changed, so the render runs again but the
  per-row caches from the previous render let unchanged rows skip layout and
  drawing (see ``engraving/incremental.py``).

The entry keeps the last render for a key so an edit can reuse its row caches.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from typing import Any

from ...models.render.schemas import BatchRenderRequest
from .engraving.incremental import RenderPlanCache

#: Only the most recent render per key is kept; this bounds memory.
MAX_ENTRIES = 8


@dataclass(slots=True)
class CachedRender:
    """The last render for one cache key."""

    text_hash: str
    pages: list[Any]
    plan: RenderPlanCache


@dataclass(slots=True)
class CachedPageFiles:
    """Files produced by the last render for one cache key.

    Kept apart from ``CachedRender`` because the pages are owned by the render
    service while the files are owned by the action layer; a page whose SVG is
    unchanged can then keep its previous files without either layer clobbering
    the other.
    """

    page_svg_hashes: tuple[str, ...] = ()
    page_file_ids: tuple[tuple[str, str | None], ...] = ()


@dataclass(slots=True)
class RenderPageCache:
    """Thread-safe map of cache key to its most recent render."""

    entries: dict[str, CachedRender] = field(default_factory=dict)
    files: dict[str, CachedPageFiles] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def get(self, key: str) -> CachedRender | None:
        with self.lock:
            return self.entries.get(key)

    def put(self, key: str, entry: CachedRender) -> None:
        entry.plan.discard_unused()
        with self.lock:
            if key in self.entries:
                del self.entries[key]
            self.entries[key] = entry
            while len(self.entries) > MAX_ENTRIES:
                del self.entries[next(iter(self.entries))]

    def get_files(self, key: str) -> CachedPageFiles | None:
        with self.lock:
            return self.files.get(key)

    def put_files(self, key: str, entry: CachedPageFiles) -> None:
        with self.lock:
            if key in self.files:
                del self.files[key]
            self.files[key] = entry
            while len(self.files) > MAX_ENTRIES:
                del self.files[next(iter(self.files))]


def document_hash(text: str, layout_key: str | None) -> str:
    """Identity of a render request: document text plus layout configuration."""
    digest = hashlib.sha256()
    digest.update(text.encode("utf-8", "replace"))
    digest.update(b"\x00")
    digest.update((layout_key or "").encode("utf-8", "replace"))
    return digest.hexdigest()


def svg_hash(svg: str) -> str:
    """Cheap identity of one page's SVG, used to skip unchanged pages."""
    return hashlib.sha256(svg.encode("utf-8", "replace")).hexdigest()[:24]


#: Shared by every request in the process.
RENDER_PAGE_CACHE = RenderPageCache()


def batch_render_cache_text(req: BatchRenderRequest) -> str:
    """Include source links as well as notation in the exact render identity."""
    return repr(
        (
            req.target_key,
            req.polyphony_mode,
            req.accidental_mode,
            req.instrument_profile,
            req.initial_measure_number,
            [
                (
                    page.jianpu_text,
                    page.jianpu_file_id,
                    page.musicxml_file_id,
                    page.title,
                    page.source_page_index,
                    page.text_anchors,
                )
                for page in req.pages
            ],
        )
    )
