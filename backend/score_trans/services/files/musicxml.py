"""从普通 XML 或压缩 MXL 读取受限大小的谱面，领域层只处理已解码的文本。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

from ...domain.parse.musicxml import musicxml_to_scores
from ...domain.xml_utils import _local_name
from ...models.common.types import InstrumentProfile
from ...models.score import DocumentState, JianpuScore
from ...utils.safe_xml import (
    safe_xml_file_text,
    safe_xml_fromstring,
    safe_zip_member_bytes,
    safe_zip_member_text,
)


def _mxl_rootfile_name(archive: ZipFile) -> str:
    try:
        container = safe_xml_fromstring(
            safe_zip_member_bytes(archive, "META-INF/container.xml"),
            source="META-INF/container.xml",
        )
    except (KeyError, ET.ParseError):
        container = None
    if container is not None:
        for rootfile in container.iter():
            if _local_name(rootfile.tag) == "rootfile":
                full_path = rootfile.get("full-path")
                if full_path:
                    return full_path
    return next(
        item
        for item in archive.namelist()
        if item.lower().endswith((".xml", ".musicxml"))
        and not item.startswith("META-INF/")
    )


def read_musicxml_text(path: Path) -> str:
    if path.suffix.lower() == ".mxl":
        with ZipFile(path) as archive:
            name = _mxl_rootfile_name(archive)
            return safe_zip_member_text(
                archive,
                name,
                source=f"{path.name}:{name}",
                allow_musicxml_doctype=True,
            )
    return safe_xml_file_text(path, allow_musicxml_doctype=True)


def musicxml_path_to_scores(
    path: Path,
    target_key: str = "C",
    title: str | None = None,
    instrument_profile: InstrumentProfile | None = None,
    *,
    document_state: DocumentState | None = None,
) -> list[JianpuScore]:
    return musicxml_to_scores(
        read_musicxml_text(path),
        target_key=target_key,
        title=title,
        instrument_profile=instrument_profile,
        document_state=document_state,
    )
