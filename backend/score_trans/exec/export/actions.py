from __future__ import annotations

import asyncio
from pathlib import Path

from score_trans.config.settings import (
    MAX_UPLOAD_FILE_BYTES,
    MAX_UPLOAD_REQUEST_BYTES,
)

from ...models.common.errors import MissingFileError, UploadTooLargeError
from ...models.common.protocols import UploadFileLike
from ...models.export.schemas import (
    ExportFilesResponse,
    ExportMidiRequest,
    ExportMidiTextRequest,
    ExportMidiTextResponse,
    ExportMusicXmlRequest,
    ExportMusicXmlTextRequest,
    ExportRenderedImagesRequest,
    ExportRenderedPdfRequest,
    ExportResponse,
)
from ...models.score import DocumentState, JianpuScore
from ...services.export.export_service import ExportService
from ...services.export.notation import prepare_playback, write_musicxml_text
from ...services.export.page_output import (
    images_to_pdf,
    svg_page_to_image,
    svg_pages_to_pdf,
)
from ...services.files.upload_service import UploadService
from ...services.jianpu.conversion import MusicXmlConverter


def _set_page_metadata(
    scores: list[JianpuScore],
    page_index: int,
    page_count: int,
    page_name: str,
    source_names: tuple[str, ...],
) -> None:
    for score in scores:
        score.page_index = page_index
        score.page_count = page_count
        score.page_input_file_name = page_name
        score.source_page_names = (
            source_names if page_index == 0 and score.part_index == 0 else ()
        )


class ExportActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        converter: MusicXmlConverter | None = None,
        export_service: ExportService | None = None,
        *,
        max_upload_file_bytes: int = MAX_UPLOAD_FILE_BYTES,
        max_upload_request_bytes: int = MAX_UPLOAD_REQUEST_BYTES,
    ) -> None:
        if max_upload_file_bytes <= 0:
            raise ValueError("max_upload_file_bytes must be greater than zero")
        if max_upload_request_bytes <= 0:
            raise ValueError("max_upload_request_bytes must be greater than zero")
        self.uploads = uploads or UploadService()
        self.converter = converter or MusicXmlConverter()
        self.export_service = export_service or ExportService()
        self.max_upload_file_bytes = max_upload_file_bytes
        self.max_upload_request_bytes = max_upload_request_bytes

    def _read_scores(
        self, req: ExportMidiRequest | ExportMusicXmlRequest
    ) -> tuple[str, list[JianpuScore]]:
        """按第一次出现的顺序合并源谱。先核对全部文件，再启动转换。"""
        ids = req.musicxml_file_ids or (
            [req.musicxml_file_id] if req.musicxml_file_id else []
        )
        if not ids:
            raise ValueError("至少需要一个 MusicXML 文件")
        paths: list[Path] = []
        for file_id in dict.fromkeys(ids):
            path = self.uploads.get_path(file_id)
            if path is None or not path.exists():
                raise MissingFileError(file_id, "MusicXML ")
            paths.append(path)
        scores = []
        state = DocumentState()
        source_names = tuple(path.name for path in paths)
        for page_index, path in enumerate(paths):
            page_scores = self.converter.build_scores(
                path, target_key=req.target_key, document_state=state
            )
            _set_page_metadata(
                page_scores, page_index, len(paths), path.name, source_names
            )
            scores.extend(page_scores)
        return paths[0].stem, scores

    def export_midi(self, req: ExportMidiRequest) -> ExportResponse:
        stem, scores = self._read_scores(req)
        output_path = self.uploads.output_path(".mid")
        self.export_service.export_midi_scores(scores, output_path)
        out_name = req.filename or f"{stem}.mid"
        file_id = self.uploads.register(output_path)
        return ExportResponse(file_id=file_id, filename=out_name)

    def export_midi_text(self, req: ExportMidiTextRequest) -> ExportMidiTextResponse:
        scores, source, muted = prepare_playback(req)
        output_path = self.uploads.output_path(".mid")
        self.export_service.export_midi_scores(
            scores,
            output_path,
            text_source=source,
            require_playable_notes=req.playback_preview,
        )
        file_id = self.uploads.register(output_path)
        return ExportMidiTextResponse(
            file_id=file_id, filename=req.filename or "score.mid", muted_lanes=muted
        )

    def export_musicxml(self, req: ExportMusicXmlRequest) -> ExportResponse:
        stem, scores = self._read_scores(req)
        if req.title:
            for score in scores:
                score.title = req.title

        out_name = req.filename or f"{stem}.musicxml"
        output_path = self.uploads.output_path(".musicxml")
        first_score = scores[0] if scores else JianpuScore()
        self.export_service.export_musicxml_scores(
            scores,
            output_path,
            title=first_score.title,
        )
        file_id = self.uploads.register(output_path)
        return ExportResponse(file_id=file_id, filename=out_name)

    def export_musicxml_text(self, req: ExportMusicXmlTextRequest) -> ExportResponse:
        output_path = self.uploads.output_path(".musicxml")
        write_musicxml_text(req, output_path, self.export_service)
        file_id = self.uploads.register(output_path)
        return ExportResponse(
            file_id=file_id, filename=req.filename or "score.musicxml"
        )

    def export_rendered_pdf(self, req: ExportRenderedPdfRequest) -> ExportResponse:
        pages = [self._read_svg_page(file_id) for file_id in req.svg_file_ids]
        output_path = self.uploads.output_path(".pdf")
        svg_pages_to_pdf(pages, output_path)
        return ExportResponse(
            file_id=self.uploads.register(output_path),
            filename=_filename_with_suffix(req.filename, ".pdf"),
        )

    def export_rendered_images(
        self, req: ExportRenderedImagesRequest
    ) -> ExportFilesResponse:
        suffix = ".jpg" if req.format == "jpeg" else ".png"
        stem = Path(req.filename).stem or "jianpu"
        files: list[ExportResponse] = []
        for index, file_id in enumerate(req.svg_file_ids):
            output_path = self.uploads.output_path(suffix)
            svg_page_to_image(
                self._read_svg_page(file_id),
                output_path,
                dpi=req.dpi,
                image_format=req.format,
            )
            filename = (
                f"{stem}{suffix}"
                if len(req.svg_file_ids) == 1
                else f"{stem}_p{index + 1}{suffix}"
            )
            files.append(
                ExportResponse(
                    file_id=self.uploads.register(output_path),
                    filename=filename,
                )
            )
        return ExportFilesResponse(files=files)

    def _read_svg_page(self, file_id: str) -> bytes:
        path = self.uploads.get_path(file_id)
        if not path or not path.exists():
            raise FileNotFoundError(f"SVG 页面不存在：{file_id}")
        data = path.read_bytes()
        if b"<svg" not in data[:4096]:
            raise ValueError(f"文件不是有效的 SVG 页面：{file_id}")
        return data

    async def export_pdf(
        self, files: list[UploadFileLike], filename: str = "jianpu.pdf"
    ) -> ExportResponse:
        if not files:
            raise ValueError("至少需要一个图片文件")

        image_pages: list[bytes] = []
        total_bytes = 0
        for uploaded in files:
            source_name = uploaded.filename or "upload"
            data = await _read_upload_bounded(
                uploaded,
                source_name=source_name,
                max_bytes=self.max_upload_file_bytes,
            )
            total_bytes += len(data)
            if total_bytes > self.max_upload_request_bytes:
                raise UploadTooLargeError(self.max_upload_request_bytes)
            if data[:8].startswith(b"\x89PNG"):
                image_pages.append(data)
            elif data[:3] == b"\xff\xd8\xff":
                image_pages.append(data)
            else:
                raise ValueError(
                    f"文件 {uploaded.filename} 不是有效的 PNG 或 JPEG 图片"
                )

        output_path = self.uploads.output_path(".pdf")
        return await asyncio.to_thread(
            self._write_pdf,
            image_pages,
            output_path,
            filename,
        )

    def _write_pdf(
        self,
        image_pages: list[bytes],
        output_path: Path,
        filename: str,
    ) -> ExportResponse:
        images_to_pdf(image_pages, output_path)
        file_id = self.uploads.register(output_path)
        return ExportResponse(file_id=file_id, filename=filename)


async def _read_upload_bounded(
    upload: UploadFileLike,
    *,
    source_name: str,
    max_bytes: int,
) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = max_bytes - total
        chunk = await upload.read(min(1024 * 1024, remaining + 1))
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            raise UploadTooLargeError(max_bytes, source_name)
        chunks.append(chunk)


def _filename_with_suffix(filename: str, suffix: str) -> str:
    path = Path(filename)
    return (
        path.name
        if path.suffix.lower() == suffix
        else f"{path.stem or 'jianpu'}{suffix}"
    )
