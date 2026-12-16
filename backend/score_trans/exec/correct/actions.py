from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from ...config.paths import USER_CACHE_ROOT
from ...models.correct.measure_region import MeasureRegion
from ...models.correct.schemas import (
    CandidateDTO,
    CorrectableEntityDTO,
    CorrectionRequest,
    CorrectionResponse,
    EntitiesResponse,
    SheetEntitiesDTO,
    SuspiciousGlyphDTO,
)
from ...services.correct.correction_service import CorrectionService
from ...services.correct.entity_service import (
    copista_entities,
    CorrectableSheet,
    CorrectableEntity,
    entity_index,
    extract_entities,
    load_source_map,
)
from ...services.files.upload_service import UploadService
from ...services.jianpu.conversion import musicxml_preceding_state
from ...services.overlay.measure_regions import read_measure_regions
from ...utils.warnings import collect_warnings, dedupe_preserve_order


class CorrectActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        correction_service: CorrectionService | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.correction_service = correction_service or CorrectionService()

    def measure_regions(self, omr_file_id: str) -> list[MeasureRegion]:
        path = self.uploads.get_path(omr_file_id)
        if not path or path.suffix.lower() != ".omr":
            return []
        return read_measure_regions(path)

    def get_entities(
        self,
        omr_file_id: str,
        source_map_file_id: str,
    ) -> EntitiesResponse:
        return _to_entities_response(
            self._load_entities(omr_file_id, source_map_file_id)
        )

    def apply_corrections(self, req: CorrectionRequest) -> CorrectionResponse:
        _validate_selection(req)
        sheets = self._load_entities(req.omr_file_id, req.source_map_file_id)
        entities = _editable_entities(req, sheets)
        glyphs = {
            glyph.glyph_id: glyph
            for sheet in sheets
            for glyph in sheet.suspicious_glyphs
        }
        temp_root = USER_CACHE_ROOT / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="correct-", dir=temp_root) as temp_dir:
            with collect_warnings() as captured:
                state, reset_tempo = musicxml_preceding_state(
                    req.preceding_pages, self.uploads
                )
                artifacts = self.correction_service.correct(
                    req.original_musicxml,
                    req.deleted_source_ids,
                    entities,
                    req.options,
                    Path(temp_dir),
                    req.candidate_selections,
                    req.text_attachments,
                    glyphs,
                    document_state=state,
                    source_tempos_only=bool(req.preceding_pages),
                    reset_source_tempo=reset_tempo,
                )
            svg_file_ids = [self.uploads.register(path) for path in artifacts.svg_paths]
        return CorrectionResponse(
            working_musicxml=artifacts.working_musicxml,
            jianpu_text=artifacts.jianpu_text,
            text_anchors=list(artifacts.text_anchors),
            text_hash=artifacts.text_hash,
            svg_file_ids=svg_file_ids,
            warnings=dedupe_preserve_order(captured),
            applied_candidate_selections=artifacts.applied_candidate_selections,
        )

    def _load_entities(
        self,
        omr_file_id: str,
        source_map_file_id: str,
    ) -> list[CorrectableSheet]:
        source_map_path = self.uploads.get_path(source_map_file_id)
        if not source_map_path or not Path(source_map_path).is_file():
            raise FileNotFoundError(f"来源映射文件不存在：{source_map_file_id}")
        mapping = load_source_map(source_map_path)
        if mapping.recognizer == "copista":
            return copista_entities(mapping)
        omr_path = self.uploads.get_path(omr_file_id)
        if not omr_path or not Path(omr_path).is_file():
            raise FileNotFoundError(f"OMR 文件不存在：{omr_file_id}")
        sheets = extract_entities(omr_path, mapping)
        if not sheets or not any(
            sheet.entities or sheet.suspicious_glyphs for sheet in sheets
        ):
            raise ValueError("该识别结果不包含可安全编辑的 MusicXML 定位信息")
        return sheets


def _to_entities_response(sheets: list[CorrectableSheet]) -> EntitiesResponse:
    return EntitiesResponse(
        sheets=[
            SheetEntitiesDTO(
                sheet_index=sheet.sheet_index,
                width=sheet.width,
                height=sheet.height,
                entities=[_entity_dto(entity) for entity in sheet.entities],
                suspicious_glyphs=[
                    SuspiciousGlyphDTO(
                        glyph_id=glyph.glyph_id,
                        bounds_x=glyph.bounds[0],
                        bounds_y=glyph.bounds[1],
                        bounds_w=glyph.bounds[2],
                        bounds_h=glyph.bounds[3],
                        hit_path=glyph.hit_path,
                        candidates=[
                            CandidateDTO(shape=s, score=v, score_kind=k)
                            for s, v, k in glyph.candidates
                        ],
                        tag=glyph.tag,
                        shape=glyph.shape,
                        grade=glyph.grade,
                        inter_id=glyph.inter_id,
                        staff=glyph.staff,
                        pitch=glyph.pitch,
                    )
                    for glyph in sheet.suspicious_glyphs
                ],
            )
            for sheet in sheets
        ]
    )


def _validate_selection(req: CorrectionRequest) -> None:
    if req.deleted_source_ids and req.candidate_selections:
        conflicts = sorted(set(req.deleted_source_ids) & set(req.candidate_selections))
        if conflicts:
            raise ValueError(f"同一标记不能同时删除并选择候选：{', '.join(conflicts)}")


def _editable_entities(
    req: CorrectionRequest, sheets: list[CorrectableSheet]
) -> dict[str, CorrectableEntity]:
    entities = entity_index(sheets)
    readonly = {key for key, entity in entities.items() if entity.tag == "inspection"}
    if readonly.intersection(req.deleted_source_ids) or readonly.intersection(
        req.candidate_selections
    ):
        raise ValueError("仅供查看的识别标记不能删除或替换")
    for key in readonly:
        del entities[key]
    return entities


def _entity_dto(entity: CorrectableEntity) -> CorrectableEntityDTO:
    return CorrectableEntityDTO(
        source_id=entity.source_id,
        inter_id=entity.inter_id,
        sheet_index=entity.sheet_index,
        tag=entity.tag,
        shape=entity.shape,
        attention=list(entity.attention),
        low_confidence=entity.low_confidence,
        grade=entity.grade,
        bounds_x=entity.bounds[0],
        bounds_y=entity.bounds[1],
        bounds_w=entity.bounds[2],
        bounds_h=entity.bounds[3],
        is_structural=entity.is_structural,
        musicxml_locator=entity.musicxml_locator or None,
        hit_path=entity.hit_path,
        candidates=[
            CandidateDTO(shape=shape, score=score, score_kind=kind)
            for shape, score, kind in entity.candidates
        ],
        current_score_kind=next(
            (
                kind
                for shape, _score, kind in entity.candidates
                if shape == entity.shape
            ),
            entity.score_kind,
        ),
    )
