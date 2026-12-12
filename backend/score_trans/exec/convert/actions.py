from __future__ import annotations

import uuid

from ...models.common.types import (
    IMAGE_SUFFIXES,
)
from ...models.convert.schemas import (
    JianpuToMusicXmlRequest,
    JianpuToMusicXmlResponse,
    MusicXmlBatchConvertRequest,
    MusicXmlBatchConvertResponse,
    MusicXmlToJianpuRequest,
    MusicXmlToJianpuResponse,
)
from ...services.files.file_service import FileService
from ...services.files.upload_service import UploadService
from ...services.jianpu.conversion import (
    JianpuConverter,
    MusicXmlConverter,
    convert_batch,
    musicxml_preceding_state,
)
from ...services.settings.settings_service import SettingsService
from ...utils.warnings import collect_warnings, dedupe_preserve_order


class ConvertActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        file_service: FileService | None = None,
        musicxml_to_jianpu: MusicXmlConverter | None = None,
        jianpu_to_musicxml: JianpuConverter | None = None,
        settings: SettingsService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.file_service = file_service or FileService()
        self.musicxml_to_jianpu = musicxml_to_jianpu or MusicXmlConverter()
        self.jianpu_to_musicxml = jianpu_to_musicxml or JianpuConverter()
        self.settings = settings or SettingsService()

    def musicxml_batch_to_jianpu(
        self, req: MusicXmlBatchConvertRequest
    ) -> MusicXmlBatchConvertResponse:
        return convert_batch(self.uploads, req)

    def musicxml_to_jianpu_response(
        self, req: MusicXmlToJianpuRequest
    ) -> MusicXmlToJianpuResponse:
        path = self.uploads.get_path(req.musicxml_file_id)
        if not path or not path.exists():
            raise FileNotFoundError(f"文件不存在：{req.musicxml_file_id}")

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
                raise FileNotFoundError(f"文件不存在：{req.jianpu_file_id}")
            xml_text = self.jianpu_to_musicxml.execute_file(path, title=req.title)
        else:
            raise ValueError("必须提供 jianpu_text 或 jianpu_file_id")

        out_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.musicxml"
        self.file_service.write_text(out_path, xml_text)
        musicxml_id = self.uploads.register(out_path)
        return JianpuToMusicXmlResponse(
            musicxml_text=xml_text, musicxml_file_id=musicxml_id
        )
