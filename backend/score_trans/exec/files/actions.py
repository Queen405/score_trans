from __future__ import annotations

import logging
from contextlib import closing
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from score_trans.config.settings import UPLOAD_PDF_DPI

from ...models.common.errors import MissingFileError, UserInputError
from ...models.common.messages import technical
from ...models.common.protocols import UploadFileLike
from ...models.files.schemas import FilesExistResponse, UploadPage, UploadResponse
from ...services.files.upload_service import UploadService
from ...services.settings.settings_service import SettingsService

MEDIA_TYPES: dict[str, str] = {
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".musicxml": "application/xml",
    ".xml": "application/xml",
    ".mxl": "application/zip",
    ".mid": "audio/midi",
    ".midi": "audio/midi",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}

logger = logging.getLogger(__name__)

_PDF_PREVIEW_MAX_PIXELS = 24_000_000
_PDF_PREVIEW_MAX_DPI = 600
_THUMBNAIL_EDGE = 640


def _preview_scale(width: float, height: float, target_width: int) -> float:
    pixel_limit = (_PDF_PREVIEW_MAX_PIXELS / (width * height)) ** 0.5
    return max(
        0.01, min(target_width / width, pixel_limit, _PDF_PREVIEW_MAX_DPI / 72.0)
    )


class FileActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        settings: SettingsService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.settings = settings

    def upload_file(self, file: UploadFileLike) -> UploadResponse:
        if not file.filename:
            raise ValueError("文件名不能为空")

        file_id = self.uploads.save(file)
        path = self.uploads.get_path(file_id)
        size = path.stat().st_size if path and path.exists() else 0

        pages: list[UploadPage] | None = None
        if path and path.suffix.lower() == ".pdf":
            pages = self._pdf_to_images(path)

        return UploadResponse(
            file_id=file_id, filename=file.filename, size=size, pages=pages
        )

    def _pdf_to_images(self, pdf_path: Path) -> list[UploadPage] | None:
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PDF 页面转换依赖不可用") from exc

        try:
            config = self.settings.load() if self.settings else self.uploads.config
            dpi = config.pdf_upload_dpi or UPLOAD_PDF_DPI
            pages: list[UploadPage] = []
            with closing(fitz.open(str(pdf_path))) as doc:
                for i in range(len(doc)):
                    img_filename = f"{pdf_path.stem}_page_{i + 1:03d}.png"
                    img_path = pdf_path.parent / img_filename
                    # 在解码下一页之前释放当前页的完整位图。
                    page = doc.load_page(i)
                    page.get_pixmap(dpi=dpi).save(str(img_path))
                    img_file_id = self.uploads.register(img_path)
                    pages.append(
                        UploadPage(
                            file_id=img_file_id, filename=img_filename, page_index=i
                        )
                    )
            return pages if pages else None
        except Exception as exc:
            logger.exception("PDF 页面转换失败: %s", pdf_path)
            raise UserInputError(
                technical("issue.pdf", str(exc)), "PDF 页面转换失败，请检查文件是否损坏"
            ) from exc

    def render_pdf_page(
        self,
        file_id: str,
        *,
        page_index: int,
        target_width: int,
        rotation: int,
    ) -> tuple[bytes, int, int]:
        path = self.uploads.get_path(file_id)
        if not path or not path.exists():
            raise MissingFileError(file_id)
        if path.suffix.lower() != ".pdf":
            raise ValueError("仅 PDF 文件支持按页高清预览")
        if rotation not in {0, 90, 180, 270}:
            raise ValueError("PDF 预览旋转角度仅支持 0、90、180、270 度")
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PDF 页面转换依赖不可用") from exc

        try:
            with fitz.open(str(path)) as doc:
                if page_index < 0 or page_index >= len(doc):
                    raise ValueError(f"PDF 页码超出范围：{page_index + 1}")
                page = doc.load_page(page_index)
                page.set_rotation((page.rotation + rotation) % 360)
                page_width = max(1.0, page.rect.width)
                page_height = max(1.0, page.rect.height)
                scale = _preview_scale(page_width, page_height, target_width)
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                if pix.width * pix.height > _PDF_PREVIEW_MAX_PIXELS:
                    # Pixmap 尺寸取整可能略微越过预算；从 PDF 重新绘制一次，
                    # 不对已生成的位图做二次重采样。
                    scale *= (
                        _PDF_PREVIEW_MAX_PIXELS / (pix.width * pix.height)
                    ) ** 0.5 * 0.9999
                    del pix
                    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                return pix.tobytes("png"), pix.width, pix.height
        except ValueError:
            raise
        except Exception as exc:
            logger.exception("PDF 高清预览失败: %s page=%s", path, page_index)
            raise ValueError("PDF 页面预览失败，请检查文件是否损坏") from exc

    def rotate_file(self, file_id: str, direction: str) -> UploadResponse:
        rotated_id, path = self.uploads.rotate_image(file_id, direction)
        return UploadResponse(
            file_id=rotated_id,
            filename=path.name,
            size=path.stat().st_size,
        )

    def render_image_thumbnail(self, file_id: str) -> bytes:
        path, media_type = self.download_file(file_id)
        if not media_type.startswith("image/") or media_type == "image/svg+xml":
            raise ValueError("仅位图文件支持缩略图")

        try:
            with Image.open(path) as image:
                if image.mode == "1":
                    image = image.convert("L")
                elif image.mode == "P":
                    image = image.convert(
                        "RGBA" if "transparency" in image.info else "RGB"
                    )
                image.thumbnail(
                    (_THUMBNAIL_EDGE, _THUMBNAIL_EDGE), Image.Resampling.LANCZOS
                )
                image = ImageOps.exif_transpose(image)
                if image.mode not in {"L", "LA", "RGB", "RGBA"}:
                    image = image.convert("RGB")
                with BytesIO() as output:
                    image.save(output, format="PNG")
                    return output.getvalue()
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError("无法读取图片缩略图") from exc

    def download_file(self, file_id: str) -> tuple[Path, str]:
        path = self.uploads.get_path(file_id)
        if not path or not path.exists():
            raise MissingFileError(file_id)
        media_type = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
        return path, media_type

    def files_exist(self, file_ids: list[str]) -> FilesExistResponse:
        unique_ids = list(dict.fromkeys(file_id for file_id in file_ids if file_id))
        exists = self.uploads.exists_many(unique_ids)
        return FilesExistResponse(
            files={file_id: exists.get(file_id, False) for file_id in file_ids}
        )

    def delete_file(self, file_id: str) -> dict[str, str]:
        self.uploads.cleanup(file_id)
        return {"status": "deleted"}
