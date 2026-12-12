from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from ...domain.jianpu import jianpu_file_to_musicxml, jianpu_to_musicxml
from ...domain.musicxml import (
    musicxml_path_to_scores,
    musicxml_to_scores,
    read_musicxml_text,
)
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.text_attachments import (
    apply_ocr_score_metadata,
    build_source_text_attachments,
)
from ...domain.voices import collect_voice_plan
from ...domain.write.jianpu_text import scores_to_jianpu_document
from ...models.common.errors import MissingFileError
from ...models.common.messages import LocalizedMessage, msg
from ...models.common.types import (
    IMAGE_SUFFIXES,
    AccidentalMode,
    InstrumentProfile,
    PolyphonyMode,
)
from ...models.convert.schemas import (
    JianpuToMusicXmlRequest,
    JianpuToMusicXmlResponse,
    MusicXmlBatchConvertRequest,
    MusicXmlBatchConvertResponse,
    MusicXmlBatchPage,
    MusicXmlBatchPageResult,
    MusicXmlNotationOptions,
    MusicXmlToJianpuRequest,
    MusicXmlToJianpuResponse,
)
from ...models.provenance.entities import JianpuDocument
from ...models.score import DocumentState, JianpuScore
from ...models.tasks.entities import ProgressCallback, report_progress
from ...services.files.file_service import FileService
from ...services.files.image_info import image_dimensions
from ...services.files.upload_service import UploadService
from ...services.ocr.core import OCRProvider
from ...services.ocr.providers import create_configured_ocr_provider
from ...services.settings.settings_service import SettingsService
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


class MusicXmlToJianpuAction:
    def execute(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        polyphony_mode: PolyphonyMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        image_path: str | Path | None = None,
        ocr_provider: OCRProvider | None = None,
    ) -> str:
        return self.execute_document(
            musicxml_path,
            target_key=target_key,
            instrument_profile=instrument_profile,
            image_path=image_path,
            ocr_provider=ocr_provider,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
        ).text

    def build_scores(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        instrument_profile: InstrumentProfile | None = None,
        image_path: str | Path | None = None,
        ocr_provider: OCRProvider | None = None,
        document_state: DocumentState | None = None,
        progress_callback: ProgressCallback | None = None,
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
            report_progress(progress_callback, "ocr", 60, msg("progress.ocr"))
            blocks = provider.recognize(Path(image_path))
            report_progress(progress_callback, "ocr_done", 65, msg("progress.ocrDone"))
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
            reset_source_tempo=reset_source_tempo,
        )


class JianpuToMusicXmlAction:
    def execute_text(self, jianpu_text: str, *, title: str | None = None) -> str:
        return jianpu_to_musicxml(jianpu_text, title=title)

    def execute_file(self, input_path: str | Path, *, title: str | None = None) -> str:
        return jianpu_file_to_musicxml(Path(input_path), title=title)


@dataclass(slots=True)
class _PendingPage:
    page_id: str
    scores: list[JianpuScore]
    options: MusicXmlNotationOptions
    reset_tempo: bool
    warnings: list[LocalizedMessage]


class ConvertActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        file_service: FileService | None = None,
        musicxml_to_jianpu: MusicXmlToJianpuAction | None = None,
        jianpu_to_musicxml: JianpuToMusicXmlAction | None = None,
        settings: SettingsService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.file_service = file_service or FileService()
        self.musicxml_to_jianpu = musicxml_to_jianpu or MusicXmlToJianpuAction()
        self.jianpu_to_musicxml = jianpu_to_musicxml or JianpuToMusicXmlAction()
        self.settings = settings or SettingsService()

    def musicxml_batch_to_jianpu(
        self, req: MusicXmlBatchConvertRequest
    ) -> MusicXmlBatchConvertResponse:
        if len({page.page_id for page in req.pages}) != len(req.pages):
            raise ValueError("批量转换的页面 ID 必须唯一")
        state = DocumentState()
        pending: list[_PendingPage] = []
        seen_page = False
        reset_tempo = False
        for page in req.pages:
            if page.kind == "gap":
                state = DocumentState()
                reset_tempo = seen_page
                continue
            seen_page = True
            if page.kind == "text":
                _advance_text_page(page, self.uploads, state)
                reset_tempo = False
                continue
            options = page.options or req
            conversion_state = replace(state) if page.jianpu_text else state
            with collect_warnings() as captured:
                scores = musicxml_to_scores(
                    _page_musicxml(page, self.uploads) or "",
                    target_key=options.target_key,
                    instrument_profile=options.instrument_profile,
                    document_state=conversion_state,
                )
                apply_ocr_score_metadata(
                    scores, page.text_attachments, document_state=conversion_state
                )
            pending.append(
                _PendingPage(page.page_id, scores, options, reset_tempo, captured)
            )
            reset_tempo = False
            if page.jianpu_text:
                state.divisions = conversion_state.divisions
                state.divisions_by_part = conversion_state.divisions_by_part
                parse_jianpu_parts(
                    page.jianpu_text, recover=True, _document_state=state
                )
        plan = collect_voice_plan(
            [
                score
                for item in pending
                if item.options.polyphony_mode == "preserve"
                for score in item.scores
            ]
        )
        results: list[MusicXmlBatchPageResult] = []
        for item in pending:
            with collect_warnings() as captured:
                document = scores_to_jianpu_document(
                    item.scores,
                    accidental_mode=item.options.accidental_mode,
                    polyphony_mode=item.options.polyphony_mode,
                    source_tempos_only=True,
                    reset_source_tempo=item.reset_tempo,
                    voice_plan=plan,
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

    def musicxml_to_jianpu_response(
        self, req: MusicXmlToJianpuRequest
    ) -> MusicXmlToJianpuResponse:
        path = self.uploads.get_path(req.musicxml_file_id)
        if not path or not path.exists():
            raise MissingFileError(req.musicxml_file_id)

        image_path = None
        if req.page_image_file_id and self.settings.get_bool("enable_omr_ocr", False):
            image_path = self.uploads.get_path(req.page_image_file_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"页面图片不存在：{req.page_image_file_id}")
            if image_path.suffix.lower() not in IMAGE_SUFFIXES:
                image_path = None

        with collect_warnings() as captured:
            state, reset_tempo = musicxml_preceding_state(
                req.preceding_pages, self.uploads
            )
            document = self.musicxml_to_jianpu.execute_document(
                path,
                target_key=req.target_key,
                accidental_mode=req.accidental_mode,
                polyphony_mode=req.polyphony_mode,
                instrument_profile=req.instrument_profile,
                image_path=image_path,
                document_state=state,
                source_tempos_only=bool(req.preceding_pages),
                reset_source_tempo=reset_tempo,
            )
        return MusicXmlToJianpuResponse(
            jianpu_text=document.text,
            text_anchors=document.anchors,
            text_hash=document.text_hash,
            warnings=dedupe_preserve_order(captured),
        )

    def jianpu_to_musicxml_response(
        self, req: JianpuToMusicXmlRequest
    ) -> JianpuToMusicXmlResponse:
        if req.jianpu_text:
            xml_text = self.jianpu_to_musicxml.execute_text(
                req.jianpu_text, title=req.title
            )
        elif req.jianpu_file_id:
            path = self.uploads.get_path(req.jianpu_file_id)
            if not path or not path.exists():
                raise MissingFileError(req.jianpu_file_id)
            xml_text = self.jianpu_to_musicxml.execute_file(path, title=req.title)
        else:
            raise ValueError("必须提供 jianpu_text 或 jianpu_file_id")

        out_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.musicxml"
        self.file_service.write_text(out_path, xml_text)
        musicxml_id = self.uploads.register(out_path)
        return JianpuToMusicXmlResponse(
            musicxml_text=xml_text, musicxml_file_id=musicxml_id
        )
