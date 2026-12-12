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
    PageCreate,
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
            BatchListItem.model_validate(batch, from_attributes=True)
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

        pages = [_new_page(page) for page in req.pages]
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
        # 传入新正文或锚点时，未显式给出的基准跟随本次值，空列表表示主动清除。
        req = req.model_copy()
        if req.text_anchor_baseline_text is None:
            req.text_anchor_baseline_text = req.jianpu_text
        if req.text_anchor_baseline_anchors is None:
            req.text_anchor_baseline_anchors = req.text_anchors
        previous = (
            self.service.get_page(page_id)
            if req.task_id == "" and req.status in ("completed", "failed")
            else None
        )
        page = self.service.update_page(page_id, req)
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
        return _batch_to_response(batch)

    def list_jianpu_snapshots(self, batch_id: int) -> list[JianpuSnapshotItem]:
        return [
            JianpuSnapshotItem.model_validate(snapshot, from_attributes=True)
            for snapshot in self.service.list_snapshots(batch_id)
        ]

    def save_batch(self, batch_id: int, req: BatchSaveRequest) -> BatchResponse:
        existing = self.service.get_batch(batch_id)
        if not existing:
            raise FileNotFoundError("Batch not found")
        existing_pages = {page.id: page for page in existing.pages}

        def saved_page(page: BatchSavePage) -> HistoryPage:
            previous = existing_pages.get(page.page_id, HistoryPage())
            values = dict(page)
            values["id"] = values.pop("page_id")
            values["original_musicxml"] = page.original_musicxml or ""
            values["working_musicxml"] = page.working_musicxml or ""
            if page.text_anchor_baseline_text is None:
                values["text_anchor_baseline_text"] = (
                    previous.text_anchor_baseline_text or previous.jianpu_text
                )
            if page.text_anchor_baseline_anchors is None:
                values["text_anchor_baseline_anchors"] = (
                    previous.text_anchor_baseline_anchors or previous.text_anchors
                )
            return HistoryPage(**values)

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
        return BatchRenderStateResponse.model_validate(batch, from_attributes=True)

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


def _new_page(page: PageCreate) -> HistoryPage:
    # 浅拷贝只取请求模型声明的字段。附件和来源锚点仍是类型化对象，交给 DAO 统一编码。
    values = dict(page)
    if not page.svg_file_id:
        values["engine_version"] = ""
    values["document_revision"] = page.document_revision or page.text_hash
    if page.text_anchor_baseline_text is None:
        values["text_anchor_baseline_text"] = page.jianpu_text
    if page.text_anchor_baseline_anchors is None:
        values["text_anchor_baseline_anchors"] = page.text_anchors
    return HistoryPage(**values)


def _page_to_response(
    page: HistoryPage, *, include_musicxml: bool = True
) -> PageResponse:
    result = PageResponse.model_validate(page, from_attributes=True)
    if include_musicxml:
        result.working_musicxml_sha256 = working_musicxml_sha256(page.working_musicxml)
    else:
        result.original_musicxml = result.working_musicxml = ""
    return result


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
            RenderPageOcrText.model_validate(item, from_attributes=True)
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
