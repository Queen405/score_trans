from __future__ import annotations

import hashlib
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
import xml.etree.ElementTree as ET

from ...models.render.navigation import (
    PageNavigation,
    PageNavigationHeaderGap,
    PageNavigationLayout,
    PageNavigationRequest,
    PagePlaybackRange,
)
from ...utils.safe_xml import safe_xml_file_text, safe_xml_fromstring
from ..files.upload_service import UploadService


def read_page_navigation(
    uploads: UploadService, request: PageNavigationRequest
) -> list[PageNavigation]:
    return [
        _read_page(uploads, file_id, request.build_missing)
        for file_id in request.svg_file_ids
    ]


def _read_page(
    uploads: UploadService, file_id: str, build_missing: bool
) -> PageNavigation:
    directory = uploads.base_dir.resolve()
    try:
        registered = uploads.get_path(file_id)
        if registered is None:
            return PageNavigation(svg_file_id=file_id, status="missing")
        path = registered.resolve()
        if path.suffix.lower() != ".svg" or not path.is_relative_to(directory):
            return PageNavigation(svg_file_id=file_id, status="invalid")
        stat = path.stat()
    except OSError:
        return PageNavigation(svg_file_id=file_id, status="missing")

    fingerprint = hashlib.sha256(
        f"{file_id}:{path}:{stat.st_size}:{stat.st_mtime_ns}".encode()
    ).hexdigest()
    cache_dir = directory.parent / "render-navigation" / "v1"
    cached = cache_dir / f"{fingerprint}.json"
    try:
        metadata = PageNavigation.model_validate_json(cached.read_bytes())
        if metadata.svg_file_id == file_id and metadata.status == "ready":
            return metadata
    except (OSError, ValueError):
        pass

    if not build_missing:
        return PageNavigation(svg_file_id=file_id, status="uncached")

    try:
        root = safe_xml_fromstring(safe_xml_file_text(path))
        if root.tag not in {"svg", "{http://www.w3.org/2000/svg}svg"}:
            raise ValueError("Expected an SVG root")
    except FileNotFoundError:
        return PageNavigation(svg_file_id=file_id, status="missing")
    except (OSError, ValueError, ET.ParseError):
        return PageNavigation(svg_file_id=file_id, status="invalid")

    ids = dict.fromkeys(
        value
        for element in root.iter()
        for value in element.get("data-source-ids", "").split()
    )
    metadata = PageNavigation(
        svg_file_id=file_id,
        status="ready",
        source_ids=list(ids),
        playback=_playback(root),
        layout=_layout(root),
    )
    temp: Path | None = None
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache_dir, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(metadata.model_dump_json().encode())
        temp.replace(cached)
    except OSError:
        # The index is disposable and a cache write failure must not hide navigation.
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
    return metadata


def _playback(svg: ET.Element) -> PagePlaybackRange | None:
    if svg.get("data-playback-version") != "1":
        return None
    try:
        start, end, ppq = (
            int(svg.get(f"data-playback-{name}", ""))
            for name in ("start-tick", "end-tick", "ppq")
        )
    except ValueError:
        return None
    if 0 <= start < end and ppq > 0:
        return PagePlaybackRange(start=start, end=end, ppq=ppq)
    return None


def _layout(svg: ET.Element) -> PageNavigationLayout | None:
    drawing = svg.get("data-layout-drawing")
    features = svg.get("data-layout-features")
    if not drawing or features is None:
        return None
    try:
        margin = float(svg.get("data-layout-margin-y", ""))
        footer = float(svg.get("data-layout-footer-y", ""))
    except ValueError:
        return None
    if not math.isfinite(margin) or not math.isfinite(footer):
        return None
    return PageNavigationLayout(
        drawing=drawing,
        margin_y=margin,
        footer_y=footer,
        features=features.split(),
        header_gap=_header_gap(svg),
    )


def _header_gap(svg: ET.Element) -> PageNavigationHeaderGap | None:
    try:
        top = float(svg.get("data-layout-header-bottom-y", ""))
        bottom = float(svg.get("data-layout-first-system-top-y", ""))
    except ValueError:
        return None
    if 0 <= top <= bottom and math.isfinite(bottom):
        return PageNavigationHeaderGap(header_bottom_y=top, first_system_top_y=bottom)
    return None
