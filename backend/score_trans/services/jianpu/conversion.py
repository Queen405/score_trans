"""一批源页按页序继承调拍和 divisions。缺页切断继承，已编辑正文按用户版本推进。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from ...domain.jianpu import jianpu_to_musicxml
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.parse.musicxml import musicxml_to_scores
from ...domain.score.part_names import unify_part_names
from ...domain.sources.text_attachments import (
    apply_ocr_score_metadata,
    build_source_text_attachments,
)
from ...domain.score.voices import collect_voice_plan, preserve_voice_scores
from ...domain.write.jianpu_text import PageWriteOptions, scores_to_jianpu_document
from ...domain.write.jianpu.part_groups import page_suffixes
from ...domain.write.jianpu.wedges import writable_wedges
from ...models.common.messages import LocalizedMessage
from ...models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    PolyphonyMode,
)
from ...models.convert.schemas import (
    MusicXmlBatchConvertRequest,
    MusicXmlBatchConvertResponse,
    MusicXmlBatchPage,
    MusicXmlBatchPageResult,
    MusicXmlNotationOptions,
)
from ...models.provenance.entities import JianpuDocument
from ...models.provenance.schemas import SourceTextAttachment
from ...models.score import DocumentState, JianpuScore
from ...services.files.image_info import image_dimensions
from ...services.files.musicxml import musicxml_path_to_scores, read_musicxml_text
from ...services.files.upload_service import UploadService
from ...services.ocr.core import OCRProvider
from ...services.ocr.providers import create_configured_ocr_provider
from ...utils.warnings import collect_warnings, dedupe_preserve_order


def _page_musicxml(page: MusicXmlBatchPage, uploads: UploadService) -> str | None:
    if page.working_musicxml:
        return page.working_musicxml
    if page.musicxml_file_id:
        path = uploads.get_path(page.musicxml_file_id)
        if path is not None and path.is_file():
            return read_musicxml_text(path)
        if page.kind == "musicxml":
            raise FileNotFoundError(f"找不到第 {page.page_id} 页的 MusicXML")
    return None


def _advance_text_page(
    page: MusicXmlBatchPage, uploads: UploadService, state: DocumentState
) -> None:
    # Editable notation decides meter and tempo. MusicXML supplies duration units
    # for the next page when it omits its own divisions.
    xml = _page_musicxml(page, uploads)
    if xml:
        xml_state = replace(state)
        musicxml_to_scores(xml, document_state=xml_state)
        state.divisions = xml_state.divisions
        state.divisions_by_part = xml_state.divisions_by_part
    parts = parse_jianpu_parts(
        page.jianpu_text or "", recover=True, _document_state=state
    )
    if not any(part.score.measures for part in parts):
        raise ValueError(f"第 {page.page_id} 页的简谱没有小节")


def musicxml_preceding_state(
    pages: list[MusicXmlBatchPage], uploads: UploadService
) -> tuple[DocumentState, bool]:
    state = DocumentState()
    for page in pages:
        if page.kind == "gap":
            state = DocumentState()
        elif page.kind == "text":
            _advance_text_page(page, uploads, state)
        elif xml := _page_musicxml(page, uploads):
            scores = musicxml_to_scores(xml, document_state=state)
            apply_ocr_score_metadata(
                scores, page.text_attachments, document_state=state
            )
    return state, bool(
        pages and pages[-1].kind == "gap" and any(page.kind != "gap" for page in pages)
    )


class MusicXmlConverter:
    def build_scores(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        instrument_profile: InstrumentProfile | None = None,
        image_path: str | Path | None = None,
        ocr_provider: OCRProvider | None = None,
        document_state: DocumentState | None = None,
    ) -> list[JianpuScore]:
        scores = musicxml_path_to_scores(
            Path(musicxml_path),
            target_key=target_key,
            instrument_profile=instrument_profile,
            document_state=document_state,
        )
        if image_path is not None:
            # Text extraction is delegated to the configured Python OCR provider.
            provider = ocr_provider or create_configured_ocr_provider()
            blocks = provider.recognize(Path(image_path))
            for score in scores:
                score.text_blocks.extend(blocks)
        return scores

    def execute_document(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        image_path: str | Path | None = None,
        ocr_provider: OCRProvider | None = None,
        document_state: DocumentState | None = None,
        source_tempos_only: bool = False,
        reset_source_tempo: bool = False,
    ) -> JianpuDocument:
        scores = self.build_scores(
            musicxml_path,
            target_key=target_key,
            instrument_profile=instrument_profile,
            image_path=image_path,
            ocr_provider=ocr_provider,
            document_state=document_state,
        )
        if scores and image_path is not None:
            try:
                width, height = image_dimensions(image_path)
                image_size = (int(width), int(height))
            except OSError:
                image_size = None
            attachments = build_source_text_attachments(
                scores[0].text_blocks, scores[0], None, image_size=image_size
            )
            apply_ocr_score_metadata(scores, attachments, document_state=document_state)
        return scores_to_jianpu_document(
            scores,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
            source_tempos_only=source_tempos_only,
            page=PageWriteOptions(reset_source_tempo=reset_source_tempo),
        )


class JianpuConverter:
    def execute_text(self, jianpu_text: str, *, title: str | None = None) -> str:
        return jianpu_to_musicxml(jianpu_text, title=title)

    def execute_file(self, input_path: str | Path, *, title: str | None = None) -> str:
        return self.execute_text(
            Path(input_path).read_text(encoding="utf-8"), title=title
        )


@dataclass(slots=True)
class _PendingPage:
    page_id: str
    scores: list[JianpuScore]
    options: MusicXmlNotationOptions
    reset_tempo: bool
    warnings: list[LocalizedMessage]


def convert_batch(
    uploads: UploadService, req: MusicXmlBatchConvertRequest
) -> MusicXmlBatchConvertResponse:
    if len({page.page_id for page in req.pages}) != len(req.pages):
        raise ValueError("批量转换的页面 ID 必须唯一")
    state = DocumentState()
    pending: list[_PendingPage] = []
    segment: list[tuple[list[JianpuScore], list[SourceTextAttachment]]] = []
    seen_page = False
    reset_tempo = False
    for page in req.pages:
        if page.kind == "gap":
            state = DocumentState()
            unify_part_names(segment)
            segment.clear()
            reset_tempo = seen_page
            continue
        seen_page = True
        if page.kind == "text":
            _advance_text_page(page, uploads, state)
            reset_tempo = False
            continue
        options = page.options or req
        conversion_state = replace(state) if page.jianpu_text else state
        with collect_warnings() as captured:
            scores = musicxml_to_scores(
                _page_musicxml(page, uploads) or "",
                target_key=options.target_key,
                instrument_profile=options.instrument_profile,
                document_state=conversion_state,
            )
            apply_ocr_score_metadata(
                scores, page.text_attachments, document_state=conversion_state
            )
        segment.append((scores, page.text_attachments))
        pending.append(
            _PendingPage(page.page_id, scores, options, reset_tempo, captured)
        )
        reset_tempo = False
        if page.jianpu_text:
            state.divisions = conversion_state.divisions
            state.divisions_by_part = conversion_state.divisions_by_part
            parse_jianpu_parts(page.jianpu_text, recover=True, _document_state=state)
    unify_part_names(segment)
    return _write_batch(pending)


def _write_batch(pending: list[_PendingPage]) -> MusicXmlBatchConvertResponse:
    pages = _batch_voices(pending)
    suffixes = iter(page_suffixes(pages))
    results: list[MusicXmlBatchPageResult] = []
    for item, rows in zip(pending, pages, strict=True):
        with collect_warnings() as captured:
            document = scores_to_jianpu_document(
                rows,
                accidental_mode=item.options.accidental_mode,
                polyphony_mode="auto"
                if item.options.polyphony_mode == "preserve"
                else item.options.polyphony_mode,
                source_tempos_only=True,
                page=PageWriteOptions(
                    group_markers=[next(suffixes) for _ in rows],
                    reset_source_tempo=item.reset_tempo,
                ),
            )
        results.append(
            MusicXmlBatchPageResult(
                page_id=item.page_id,
                jianpu_text=document.text,
                text_anchors=document.anchors,
                text_hash=document.text_hash,
                warnings=dedupe_preserve_order([*item.warnings, *captured]),
            )
        )
    return MusicXmlBatchConvertResponse(pages=results)


def _batch_voices(pending: list[_PendingPage]) -> list[list[JianpuScore]]:
    plan = collect_voice_plan(
        [
            score
            for item in pending
            if item.options.polyphony_mode == "preserve"
            for score in item.scores
        ]
    )
    pages = [
        preserve_voice_scores(item.scores, voice_plan=plan)
        if item.options.polyphony_mode == "preserve"
        else item.scores
        for item in pending
    ]
    pages = writable_wedges(pages)
    return pages
