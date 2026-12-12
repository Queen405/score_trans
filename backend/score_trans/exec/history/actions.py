from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from ...models.common.messages import msg
from ...models.history.entities import (
    HistoryBatch,
    HistoryPage,
    HistoryRenderPageOcrText,
    working_musicxml_sha256,
)
from ...models.history.recognition import RecognitionFeed, RecognitionPhaseRequest
from ...models.history.schemas import (
    BatchCreateRequest,
    BatchJianpuTextUpdate,
    BatchListItem,
    BatchPageOrderRequest,
    BatchRenderStateResponse,
    BatchRenderStateUpdate,
    BatchResponse,
    BatchSavePage,
    BatchSaveRequest,
    DeleteAllResponse,
    HistoryDisplayName,
    JianpuSnapshotItem,
    PageResponse,
    PageUpdate,
    RenderPageOcrText,
)
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.history.history_service import HistoryService
from ...services.jianpu.musicxml_service import try_save_manual_jianpu_musicxml
from ...utils.safe_xml import safe_xml_fromstring
from ..composition import shared_uploads
from ..tasks.recognition import recognition_session

logger = logging.getLogger(__name__)


class HistoryActions:
    def recognition_feed(self, after: int | None = None) -> RecognitionFeed:
        return recognition_session.feed(after)

    def recognition_overlay(self, task_id: str, event_id: int) -> bytes | None:
        return recognition_session.overlay(task_id, event_id)

    async def recognition_stream(self, after: int) -> AsyncIterator[str]:
        while True:
            result = self.recognition_feed(after)
            if result.events:
                after = result.cursor
                yield f"data: {result.model_dump_json()}\n\n"
            else:
                yield ": keep-alive\n\n"
                await asyncio.sleep(0.15)

    def record_recognition_phase(
        self, task_id: str, req: RecognitionPhaseRequest
    ) -> None:
        phase = req.phase
        messages = {
            "transcribing": msg("progress.transcribing"),
            "saving": msg("progress.saving"),
            "failed": msg("progress.saveFailed"),
        }
        status = "failed" if phase == "failed" else "running"
        recognition_session.record(
            task_id,
            status,
            phase,
            messages[phase],
        )

    def __init__(
        self,
        service: HistoryService | None = None,
        uploads: UploadService | None = None,
    ) -> None:
        self.service = service or HistoryService()
        self.uploads = uploads

    def count_batches(self) -> int:
        return self.service.count_batches()

    def list_history(
        self, *, limit: int | None = None, before_id: int | None = None
    ) -> list[BatchListItem]:
        return [
            BatchListItem(
                id=batch.id,
                created_at=batch.created_at,
                page_count=batch.page_count,
                status=batch.status,
                first_file_name=batch.first_file_name,
                last_completed_at=batch.last_completed_at,
                source_types=batch.source_types,
                display_name=batch.display_name,
            )
            for batch in self.service.list_batch_summaries(
                limit=limit, before_id=before_id
            )
        ]

    def create_batch(self, req: BatchCreateRequest) -> BatchResponse:
        manual_id = str(req.manual_jianpu_id) if req.manual_jianpu_id else None
        if manual_id:
            existing = self.service.get_manual_jianpu_batch(manual_id)
            if existing:
                return _batch_to_response(existing)
            if len(req.pages) != 1 or req.pages[0].input_file_id:
                raise ValueError("手写简谱批次需要一个没有上传文件的历史页")

        pages = [
            HistoryPage(
                input_file_name=p.input_file_name,
                input_file_id=p.input_file_id,
                source_document_file_id=p.source_document_file_id,
                source_document_name=p.source_document_name,
                source_page_index=p.source_page_index,
                source_rotation=p.source_rotation,
                task_id=p.task_id,
                musicxml_file_id=p.musicxml_file_id,
                jianpu_text=p.jianpu_text,
                ocr_text=p.ocr_text,
                text_attachments=p.text_attachments,
                svg_file_id=p.svg_file_id,
                engine_version=p.engine_version if p.svg_file_id else "",
                document_revision=p.document_revision or p.text_hash,
                overlay_svg_file_id=p.overlay_svg_file_id,
                overlay_file_id=p.overlay_file_id,
                source_map_file_id=p.source_map_file_id,
                text_hash=p.text_hash,
                text_anchors=p.text_anchors,
                text_anchor_baseline_text=(
                    p.text_anchor_baseline_text
                    if p.text_anchor_baseline_text is not None
                    else p.jianpu_text
                ),
                text_anchor_baseline_anchors=(
                    p.text_anchor_baseline_anchors
                    if p.text_anchor_baseline_anchors is not None
                    else p.text_anchors
                ),
                status=p.status,
                error_message=p.error_message,
                omr_file_id=p.omr_file_id,
                original_musicxml=p.original_musicxml,
                working_musicxml=p.working_musicxml,
                deleted_source_ids=p.deleted_source_ids,
                recognition_candidate_selections=p.recognition_candidate_selections,
            )
            for p in req.pages
        ]
        if manual_id:
            page = pages[0]
            self._update_manual_jianpu_page(page, req.jianpu_text)

        return _batch_to_response(
            self.service.create_batch(
                pages,
                req.render_page_file_ids,
                jianpu_text=req.jianpu_text,
                render_page_ocr_texts=[
                    HistoryRenderPageOcrText(
                        page_index=item.page_index,
                        ocr_text=item.ocr_text,
                    )
                    for item in req.render_page_ocr_texts
                ],
                render_output_stale=req.render_output_stale,
                render_layout_key=req.render_layout_key,
                render_layout_override=req.render_layout_override,
                manual_jianpu_id=manual_id,
            )
        )

    def _update_manual_jianpu_page(
        self, page: HistoryPage, text: str, previous: HistoryPage | None = None
    ) -> None:
        uploads = self.uploads or shared_uploads()
        page.jianpu_text = text
        if (
            previous
            and previous.jianpu_text == text
            and previous.working_musicxml
            and previous.musicxml_file_id
            and uploads.get_path(previous.musicxml_file_id) is not None
        ):
            page.musicxml_file_id = previous.musicxml_file_id
            page.working_musicxml = previous.working_musicxml
        else:
            fallback_title = (
                previous.input_file_name if previous else page.input_file_name
            )
            generated = try_save_manual_jianpu_musicxml(text, fallback_title, uploads)
            if generated is None:
                page.working_musicxml = ""
                page.musicxml_file_id = ""
            else:
                title, page.working_musicxml, page.musicxml_file_id = generated
                if previous is None:
                    page.input_file_name = title
        page.original_musicxml = (
            previous.original_musicxml if previous else ""
        ) or page.working_musicxml

    def get_history(
        self, batch_id: int, *, include_musicxml: bool = True
    ) -> BatchResponse:
        batch = self.service.get_batch(batch_id, include_musicxml=include_musicxml)
        if not batch:
            raise FileNotFoundError("Batch not found")
        return _batch_to_response(batch, include_musicxml=include_musicxml)

    def get_history_page(self, page_id: int) -> PageResponse:
        page = self.service.get_page(page_id)
        if not page:
            raise FileNotFoundError("Page not found")
        if not page.original_musicxml and page.omr_file_id:
            page = self._restore_original_musicxml(page)
        return _page_to_response(page)

    def rename_batch(
        self, batch_id: int, req: HistoryDisplayName
    ) -> HistoryDisplayName:
        name = self.service.set_batch_display_name(batch_id, req.display_name)
        if name is None:
            raise FileNotFoundError("Batch not found")
        return HistoryDisplayName(display_name=name)

    def rename_page(self, page_id: int, req: HistoryDisplayName) -> HistoryDisplayName:
        if not self.service.set_page_display_name(page_id, req.display_name):
            raise FileNotFoundError("Page not found")
        return req

    def _restore_original_musicxml(self, page: HistoryPage) -> HistoryPage:
        file_id = page.musicxml_file_id
        if not re.fullmatch(r"[0-9a-f]{12}", file_id):
            return page
        try:
            path = (self.uploads or shared_uploads()).get_path(file_id)
            if not path or path.suffix.lower() not in {".xml", ".musicxml", ".mxl"}:
                return page
            original = FileService().read_musicxml_text(path)
            root = safe_xml_fromstring(original, allow_musicxml_doctype=True)
            if root.tag.rsplit("}", 1)[-1] not in {"score-partwise", "score-timewise"}:
                raise ValueError("文件根节点不是 MusicXML 乐谱")
        except (
            OSError,
            ValueError,
            ParseError,
            BadZipFile,
            KeyError,
            StopIteration,
        ) as exc:
            logger.warning("无法恢复历史页 %s 的原始 MusicXML：%s", page.id, exc)
            return page
        restored = self.service.restore_page_musicxml(page.id, file_id, original)
        if restored is None:
            raise FileNotFoundError("Page not found")
        return restored

    def update_history_page(self, page_id: int, req: PageUpdate) -> PageResponse:
        baseline_text = req.text_anchor_baseline_text
        if baseline_text is None and req.jianpu_text is not None:
            baseline_text = req.jianpu_text
        baseline_anchors = req.text_anchor_baseline_anchors
        if baseline_anchors is None and req.text_anchors is not None:
            baseline_anchors = req.text_anchors
        previous = (
            self.service.get_page(page_id)
            if req.task_id == "" and req.status in ("completed", "failed")
            else None
        )
        page = self.service.update_page(
            page_id,
            input_file_name=req.input_file_name,
            input_file_id=req.input_file_id,
            source_rotation=req.source_rotation,
            task_id=req.task_id,
            musicxml_file_id=req.musicxml_file_id,
            jianpu_text=req.jianpu_text if req.jianpu_text is not None else None,
            ocr_text=req.ocr_text,
            text_attachments=req.text_attachments,
            svg_file_id=req.svg_file_id,
            engine_version=req.engine_version,
            document_revision=req.document_revision,
            overlay_svg_file_id=req.overlay_svg_file_id,
            overlay_file_id=req.overlay_file_id,
            source_map_file_id=req.source_map_file_id,
            text_hash=req.text_hash,
            text_anchors=req.text_anchors,
            text_anchor_baseline_text=baseline_text,
            text_anchor_baseline_anchors=baseline_anchors,
            status=req.status,
            error_message=req.error_message,
            omr_file_id=req.omr_file_id,
            original_musicxml=req.original_musicxml,
            working_musicxml=req.working_musicxml,
            deleted_source_ids=req.deleted_source_ids,
            recognition_candidate_selections=req.recognition_candidate_selections,
        )
        if not page:
            raise FileNotFoundError("Page not found")
        if previous is not None and previous.task_id:
            if req.status == "completed":
                recognition_session.record(
                    previous.task_id, "saved", "saved", msg("progress.pageSaved")
                )
            else:
                recognition_session.record(
                    previous.task_id,
                    "failed",
                    "failed",
                    msg("progress.failed"),
                )
        return _page_to_response(page)

    def update_batch_jianpu_text(
        self, batch_id: int, req: BatchJianpuTextUpdate
    ) -> BatchResponse:
        batch = self.service.update_batch_jianpu_text(
            batch_id, req.jianpu_text, source=req.source
        )
        if not batch:
            raise FileNotFoundError("Batch not found")
        if req.source != "auto":
            self.service.push_snapshot(batch_id, req.jianpu_text, req.source)
        return _batch_to_response(batch)

    def list_jianpu_snapshots(self, batch_id: int) -> list[JianpuSnapshotItem]:
        return [
            JianpuSnapshotItem(
                id=snapshot.id,
                batch_id=snapshot.batch_id,
                jianpu_text=snapshot.jianpu_text,
                source=snapshot.source,
                created_at=snapshot.created_at,
            )
            for snapshot in self.service.list_snapshots(batch_id)
        ]

    def save_batch(self, batch_id: int, req: BatchSaveRequest) -> BatchResponse:
        existing = self.service.get_batch(batch_id)
        if not existing:
            raise FileNotFoundError("Batch not found")
        existing_pages = {page.id: page for page in existing.pages}

        def saved_page(page: BatchSavePage) -> HistoryPage:
            previous = existing_pages.get(page.page_id, HistoryPage())
            return HistoryPage(
                id=page.page_id,
                task_id=page.task_id,
                musicxml_file_id=page.musicxml_file_id,
                notation_options=page.notation_options,
                jianpu_text=page.jianpu_text,
                ocr_text=page.ocr_text,
                text_attachments=page.text_attachments,
                svg_file_id=page.svg_file_id,
                overlay_file_id=page.overlay_file_id,
                source_map_file_id=page.source_map_file_id,
                text_hash=page.text_hash,
                text_anchors=page.text_anchors,
                text_anchor_baseline_text=(
                    page.text_anchor_baseline_text
                    if page.text_anchor_baseline_text is not None
                    else previous.text_anchor_baseline_text or previous.jianpu_text
                ),
                text_anchor_baseline_anchors=(
                    page.text_anchor_baseline_anchors
                    if page.text_anchor_baseline_anchors is not None
                    else previous.text_anchor_baseline_anchors or previous.text_anchors
                ),
                status=page.status,
                error_message=page.error_message,
                omr_file_id=page.omr_file_id,
                original_musicxml=page.original_musicxml or "",
                working_musicxml=page.working_musicxml or "",
                deleted_source_ids=page.deleted_source_ids,
                recognition_candidate_selections=page.recognition_candidate_selections,
            )

        pages = [saved_page(page) for page in req.pages]
        if existing.manual_jianpu_id:
            if len(pages) != 1 or pages[0].id != existing.pages[0].id:
                raise ValueError("手写简谱批次必须保存原有的历史页")
            self._update_manual_jianpu_page(
                pages[0], req.jianpu_text, existing.pages[0]
            )

        batch = self.service.save_batch(
            batch_id,
            pages,
            jianpu_text=req.jianpu_text,
            source=req.source,
            expected=req.expected,
            pending_jianpu_page_ids=req.pending_jianpu_page_ids,
            render_page_file_ids=req.render_page_file_ids,
            render_page_ocr_texts=[
                HistoryRenderPageOcrText(
                    page_index=item.page_index,
                    ocr_text=item.ocr_text,
                )
                for item in req.render_page_ocr_texts
            ],
            render_output_stale=req.render_output_stale,
            render_layout_key=req.render_layout_key,
            render_layout_override=req.render_layout_override,
        )
        if not batch:
            raise FileNotFoundError("Batch not found")
        if req.source == "auto":
            for saved in req.pages:
                previous = existing_pages.get(saved.page_id)
                if (
                    previous
                    and previous.task_id
                    and not saved.task_id
                    and saved.status in {"completed", "transcription_pending"}
                ):
                    message = (
                        msg("progress.pagePending")
                        if saved.status == "transcription_pending"
                        else msg("progress.saved")
                    )
                    recognition_session.record(
                        previous.task_id, "saved", "saved", message
                    )
        return _batch_to_response(batch)

    def update_batch_render_state(
        self, batch_id: int, req: BatchRenderStateUpdate
    ) -> BatchRenderStateResponse:
        batch = self.service.update_batch_render_state(
            batch_id,
            req.render_page_file_ids,
            [
                HistoryRenderPageOcrText(
                    page_index=item.page_index,
                    ocr_text=item.ocr_text,
                )
                for item in req.render_page_ocr_texts
            ],
            render_output_stale=req.render_output_stale,
            render_layout_key=req.render_layout_key,
            render_layout_override=req.render_layout_override,
            load_batch=False,
            expected_render_state_revision=req.expected_render_state_revision,
        )
        if not batch:
            raise FileNotFoundError("Batch not found")
        return BatchRenderStateResponse(
            id=batch.id,
            render_page_file_ids=batch.render_page_file_ids,
            engine_version=batch.engine_version,
            render_layout_key=batch.render_layout_key,
            render_layout_override=batch.render_layout_override,
            render_page_ocr_texts=[
                RenderPageOcrText(page_index=item.page_index, ocr_text=item.ocr_text)
                for item in batch.render_page_ocr_texts
            ],
            render_output_stale=batch.render_output_stale,
        )

    def reorder_pages(self, batch_id: int, req: BatchPageOrderRequest) -> BatchResponse:
        page_orders = [(item.page_id, item.jianpu_text) for item in req.pages]
        batch = self.service.reorder_pages(batch_id, req.jianpu_text, page_orders)
        if not batch:
            raise FileNotFoundError("Batch not found")
        return _batch_to_response(batch)

    def delete_history(self, batch_id: int) -> dict[str, bool]:
        if not self.service.delete_batch(batch_id):
            raise FileNotFoundError("Batch not found")
        recognition_session.forget(batch_id)
        return {"ok": True}

    def delete_all_history(self) -> DeleteAllResponse:
        deleted = self.service.delete_all()
        recognition_session.forget()
        return DeleteAllResponse(deleted_count=deleted)


def _page_to_response(
    page: HistoryPage, *, include_musicxml: bool = True
) -> PageResponse:
    return PageResponse(
        id=page.id,
        batch_id=page.batch_id,
        display_name=page.display_name,
        input_file_name=page.input_file_name,
        input_file_id=page.input_file_id,
        source_document_file_id=page.source_document_file_id,
        source_document_name=page.source_document_name,
        source_page_index=page.source_page_index,
        source_rotation=page.source_rotation,
        task_id=page.task_id,
        musicxml_file_id=page.musicxml_file_id,
        notation_options=page.notation_options,
        jianpu_text=page.jianpu_text,
        ocr_text=page.ocr_text,
        text_attachments=page.text_attachments,
        svg_file_id=page.svg_file_id,
        engine_version=page.engine_version,
        document_revision=page.document_revision,
        overlay_svg_file_id=page.overlay_svg_file_id,
        overlay_file_id=page.overlay_file_id,
        source_map_file_id=page.source_map_file_id,
        text_hash=page.text_hash,
        text_anchors=page.text_anchors,
        text_anchor_baseline_text=page.text_anchor_baseline_text,
        text_anchor_baseline_anchors=page.text_anchor_baseline_anchors,
        status=page.status,
        error_message=page.error_message,
        completed_at=page.completed_at,
        omr_file_id=page.omr_file_id,
        original_musicxml=page.original_musicxml if include_musicxml else "",
        working_musicxml=page.working_musicxml if include_musicxml else "",
        working_musicxml_sha256=(
            working_musicxml_sha256(page.working_musicxml) if include_musicxml else None
        ),
        deleted_source_ids=page.deleted_source_ids,
        recognition_candidate_selections=page.recognition_candidate_selections,
    )


def _batch_to_response(
    batch: HistoryBatch, *, include_musicxml: bool = True
) -> BatchResponse:
    return BatchResponse(
        id=batch.id,
        display_name=batch.display_name,
        created_at=batch.created_at,
        page_count=batch.page_count,
        status=batch.status,
        jianpu_text=batch.jianpu_text,
        manual_jianpu_id=batch.manual_jianpu_id,
        pending_jianpu_page_ids=batch.pending_jianpu_page_ids,
        render_page_file_ids=_batch_render_page_file_ids(batch),
        engine_version=batch.engine_version,
        render_layout_key=batch.render_layout_key,
        render_layout_override=batch.render_layout_override,
        document_revision=batch.document_revision,
        render_page_ocr_texts=[
            RenderPageOcrText(
                page_index=item.page_index,
                ocr_text=item.ocr_text,
            )
            for item in batch.render_page_ocr_texts
        ],
        render_output_stale=batch.render_output_stale,
        render_state_revision=batch.render_state_revision(),
        pages=[
            _page_to_response(p, include_musicxml=include_musicxml) for p in batch.pages
        ],
    )


def _batch_render_page_file_ids(batch: HistoryBatch) -> list[str]:
    if batch.render_page_file_ids or batch.render_output_stale:
        return batch.render_page_file_ids
    return [page.svg_file_id for page in batch.pages if page.svg_file_id]
