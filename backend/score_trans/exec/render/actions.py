from __future__ import annotations

import json
import uuid

from ...models.render.navigation import PageNavigation, PageNavigationRequest
from ...models.render.schemas import (
    BatchMeasurePreviewRequest,
    BatchMeasurePreviewResponse,
    BatchRenderRequest,
    BatchRenderResponse,
    FinalRenderRequest,
    FinalRenderResponse,
    LiveJianpuSvgRequest,
    LiveJianpuSvgResponse,
    MeasureEditIndexRequest,
    MeasureEditIndexResponse,
    NormalizeJianpuTextRequest,
    NormalizeJianpuTextResponse,
    PreservingLayoutRequest,
    PreservingLayoutResponse,
    RenderJianpuSvgRequest,
    RenderJianpuSvgResponse,
    RenderJianpuTextSvgRequest,
    RenderJianpuTextSvgResponse,
)
from ...models.score import TextBlock
from ...services.files.image_info import image_dimensions
from ...services.files.upload_service import UploadService
from ...services.ocr.providers import create_configured_ocr_provider
from ...services.render.batch import (
    BatchPublication,
    _request_measure_number_mode,
    _request_show_measure_numbers,
)
from ...services.render.main import (
    render_jianpu_svg,
    render_live_measure_preview,
)
from ...services.render.options import A4LayoutOptions, RenderOptions
from ...services.render.page_files import register_pages
from ...services.render.page_navigation import read_page_navigation
from ...services.render.page_text import _parse_ocr_text, _serialize_ocr_text
from ...services.render.score_input import TextPublication, XmlPublication, prepare_text
from ...utils.safe_xml import safe_xml_file_text, safe_xml_fromstring


class RenderActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        musicxml_renderer: XmlPublication | None = None,
        text_renderer: TextPublication | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.musicxml_renderer = musicxml_renderer or XmlPublication()
        self.text_renderer = text_renderer or TextPublication()
        self.batch = BatchPublication(
            self.uploads, self.musicxml_renderer, self.text_renderer
        )

    def page_navigation(self, req: PageNavigationRequest) -> list[PageNavigation]:
        return read_page_navigation(self.uploads, req)

    def render_jianpu_svg(self, req: RenderJianpuSvgRequest) -> RenderJianpuSvgResponse:
        path = self.uploads.get_path(req.musicxml_file_id)
        if not path or not path.exists():
            raise FileNotFoundError(f"文件不存在：{req.musicxml_file_id}")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        paths = self.musicxml_renderer.execute_a4_pages(
            path,
            svg_path,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=req.initial_measure_number,
            title=req.title,
            layout=A4LayoutOptions.from_request(req),
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
        )
        pages = register_pages(self.uploads, paths)
        return RenderJianpuSvgResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
        )

    def render_jianpu_text_svg(
        self, req: RenderJianpuTextSvgRequest
    ) -> RenderJianpuTextSvgResponse:
        normalized_text: str | None = None
        if req.jianpu_text:
            if req.text_anchors:
                normalized_text = req.jianpu_text
            else:
                normalized_text = prepare_text(req.jianpu_text, req.title, preview=True)
            input_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.txt"
            input_path.write_text(normalized_text, encoding="utf-8")
        elif req.jianpu_file_id:
            input_path = self.uploads.get_path(req.jianpu_file_id)
            if not input_path or not input_path.exists():
                raise FileNotFoundError(f"文件不存在：{req.jianpu_file_id}")
        else:
            raise ValueError("必须提供 jianpu_text 或 jianpu_file_id")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        ocr_blocks: list[TextBlock] | None = None
        anchor_options = {"text_anchors": req.text_anchors} if req.text_anchors else {}
        if req.page_image_file_id:
            image_path = self.uploads.get_path(req.page_image_file_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"页面图片不存在：{req.page_image_file_id}")
            if req.ocr_text:
                ocr_blocks = _parse_ocr_text(req.ocr_text)
            elif req.include_ocr_text:
                ocr_blocks = create_configured_ocr_provider().recognize(image_path)
            paths = self.text_renderer.execute_a4_pages(
                input_path,
                svg_path,
                title=req.title,
                show_measure_numbers=_request_show_measure_numbers(req),
                measure_number_mode=_request_measure_number_mode(req),
                initial_measure_number=req.initial_measure_number,
                **anchor_options,
                layout=A4LayoutOptions.from_request(req),
                break_beams_at_beat=req.jianpu_break_beams_at_beat,
            )
        else:
            paths = self.text_renderer.execute_a4_pages(
                input_path,
                svg_path,
                title=req.title,
                show_measure_numbers=_request_show_measure_numbers(req),
                measure_number_mode=_request_measure_number_mode(req),
                initial_measure_number=req.initial_measure_number,
                **anchor_options,
                layout=A4LayoutOptions.from_request(req),
                break_beams_at_beat=req.jianpu_break_beams_at_beat,
            )
        pages = register_pages(self.uploads, paths)

        return RenderJianpuTextSvgResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
            ocr_text=_serialize_ocr_text(ocr_blocks)
            if ocr_blocks is not None
            else None,
            jianpu_text=req.jianpu_text,
        )

    def render_live_jianpu_svg(
        self, req: LiveJianpuSvgRequest
    ) -> LiveJianpuSvgResponse:
        options = RenderOptions(
            title="",
            width=800,
            margin=24,
            show_measure_numbers=bool(req.show_measure_numbers),
            measure_number_mode=req.measure_number_mode,
            initial_measure_number=req.initial_measure_number,
            show_title=False,
            show_page_number=False,
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
            note_font=req.jianpu_note_font,
            note_weight=req.jianpu_note_weight,
        )
        if req.cursor_offset is not None:
            return render_live_measure_preview(
                req.jianpu_text, req.cursor_offset, options
            )
        else:
            svg = render_jianpu_svg(req.jianpu_text, options)
        return LiveJianpuSvgResponse(svg=svg, jianpu_text=req.jianpu_text)

    def normalize_jianpu_text(
        self, req: NormalizeJianpuTextRequest
    ) -> NormalizeJianpuTextResponse:
        return NormalizeJianpuTextResponse(
            jianpu_text=prepare_text(req.jianpu_text, req.title, preview=False)
        )

    def render_preserving_layout(
        self, req: PreservingLayoutRequest
    ) -> PreservingLayoutResponse:
        response = self._render_preserving_page(req, require_page_image=True)
        return PreservingLayoutResponse(**response.model_dump())

    def render_final_output(self, req: FinalRenderRequest) -> FinalRenderResponse:
        return self._render_final_a4(req)

    def render_batch_a4(self, req: BatchRenderRequest) -> BatchRenderResponse:
        return self.batch.render(req)

    def measure_edit_index(
        self, req: MeasureEditIndexRequest
    ) -> MeasureEditIndexResponse:
        path = self.uploads.get_path(req.svg_file_id)
        if path is None or path.suffix.lower() != ".svg":
            return MeasureEditIndexResponse()
        svg = safe_xml_fromstring(safe_xml_file_text(path))
        embedded = svg.get("data-measure-edit-boxes")
        if embedded is not None:
            return MeasureEditIndexResponse(boxes=json.loads(embedded))
        return MeasureEditIndexResponse()

    def render_batch_measure_preview(
        self, req: BatchMeasurePreviewRequest
    ) -> BatchMeasurePreviewResponse:
        # The editor sends a bounded source slice, never a document render request.
        from ...services.render.main import render_measure_edit_draft

        return render_measure_edit_draft(req)

    def _render_final_a4(self, req: FinalRenderRequest) -> FinalRenderResponse:
        musicxml_path = self.uploads.get_path(req.musicxml_file_id)
        if not musicxml_path or not musicxml_path.exists():
            raise FileNotFoundError(f"MusicXML 文件不存在：{req.musicxml_file_id}")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        paths = self.musicxml_renderer.execute_a4_pages(
            musicxml_path,
            svg_path,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=req.initial_measure_number,
            title=req.title,
            layout=A4LayoutOptions.from_request(req),
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
        )
        pages = register_pages(self.uploads, paths)
        return FinalRenderResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
            page_width=pages[0].page_width,
            page_height=pages[0].page_height,
        )

    def _render_preserving_page(
        self,
        req: FinalRenderRequest | PreservingLayoutRequest,
        *,
        require_page_image: bool,
    ) -> FinalRenderResponse:
        musicxml_path = self.uploads.get_path(req.musicxml_file_id)
        if not musicxml_path or not musicxml_path.exists():
            raise FileNotFoundError(f"MusicXML 文件不存在：{req.musicxml_file_id}")

        image_path = None
        page_width = 1600.0
        page_height = 1200.0
        if req.page_image_file_id:
            image_path = self.uploads.get_path(req.page_image_file_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"页面图片不存在：{req.page_image_file_id}")
            page_width, page_height = image_dimensions(image_path)
        elif require_page_image:
            raise ValueError("必须提供 page_image_file_id")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        self.musicxml_renderer.execute_page(
            musicxml_path,
            svg_path,
            page_width=page_width,
            page_height=page_height,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            title=req.title,
        )
        return FinalRenderResponse(
            svg_file_id=self.uploads.register(svg_path),
            pages=[],
            page_width=page_width,
            page_height=page_height,
        )
