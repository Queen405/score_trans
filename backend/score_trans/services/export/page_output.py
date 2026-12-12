"""将原图或出版 SVG 输出为纸张尺寸固定的 PDF 与栅格图片。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import fitz

_A4_WIDTH_PT = 210.0 / 25.4 * 72.0
_A4_HEIGHT_PT = 297.0 / 25.4 * 72.0


def images_to_pdf(image_pages: list[bytes], output_path: Path) -> Path:
    a4_width = 595.0
    a4_height = 842.0
    doc = fitz.open()
    for img_data in image_pages:
        is_jpeg = img_data[:3] == b"\xff\xd8\xff"
        src_doc = fitz.open("png" if not is_jpeg else "jpg", img_data)
        page_rect = src_doc[0].rect
        w, h = page_rect.width, page_rect.height
        page = doc.new_page(width=a4_width, height=a4_height)
        scale = min(a4_width / w, a4_height / h)
        target_w = w * scale
        target_h = h * scale
        left = (a4_width - target_w) / 2
        top = (a4_height - target_h) / 2
        if is_jpeg:
            page.insert_image(
                fitz.Rect(left, top, left + target_w, top + target_h),
                stream=img_data,
            )
        else:
            page.insert_image(
                fitz.Rect(left, top, left + target_w, top + target_h),
                pixmap=src_doc[0].get_pixmap(),
            )
        src_doc.close()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    doc.close()
    return output_path


_HIDDEN_TEXT_RE = re.compile(
    rb'<text\b[^>]*\bopacity="0+(?:\.0+)?"[^>]*(?:/>|>.*?</text>)',
    re.DOTALL,
)


def _strip_invisible_text(svg_data: bytes) -> bytes:
    """剔除 opacity=0 的辅助文本节点；MuPDF 忽略 opacity，会把它们画进 PDF/PNG。"""
    try:
        return _HIDDEN_TEXT_RE.sub(b"", svg_data)
    except Exception:
        return svg_data


def svg_pages_to_pdf(svg_pages: list[bytes], output_path: Path) -> Path:
    if not svg_pages:
        raise ValueError("至少需要一个 SVG 页面")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    target = fitz.open()
    try:
        for svg_data in svg_pages:
            source = fitz.open("svg", _strip_invisible_text(svg_data))
            try:
                pdf_data = source.convert_to_pdf()
            finally:
                source.close()
            page_doc = fitz.open("pdf", pdf_data)
            try:
                page = target.new_page(width=_A4_WIDTH_PT, height=_A4_HEIGHT_PT)
                page.show_pdf_page(page.rect, page_doc, 0)
            finally:
                page_doc.close()
        target.save(str(output_path))
    finally:
        target.close()
    return output_path


def svg_page_to_image(
    svg_data: bytes,
    output_path: Path,
    *,
    dpi: int = 300,
    image_format: Literal["png", "jpeg"] = "png",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    source = fitz.open("svg", _strip_invisible_text(svg_data))
    converted = None
    document = None
    try:
        converted = fitz.open("pdf", source.convert_to_pdf())
        document = fitz.open()
        page = document.new_page(width=_A4_WIDTH_PT, height=_A4_HEIGHT_PT)
        page.show_pdf_page(page.rect, converted, 0)
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), alpha=False
        )
        pixmap.save(str(output_path), output="jpg" if image_format == "jpeg" else "png")
    finally:
        if document is not None:
            document.close()
        if converted is not None:
            converted.close()
        source.close()
    return output_path
