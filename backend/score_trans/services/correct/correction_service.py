from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ...domain.notation.accidentals import score_with_accidental_mode
from ...domain.sources.text_attachments import apply_ocr_score_metadata
from ...domain.score.voices import preserve_voice_scores
from ...domain.write.jianpu_text import PageWriteOptions, scores_to_jianpu_document
from ...models.common.types import normalize_instrument_profile
from ...models.correct.schemas import ConversionOptionsDTO
from ...models.provenance.schemas import SourceTextAttachment, TextAnchor
from ...models.score import DocumentState, JianpuScore
from ...services.files.musicxml import musicxml_path_to_scores
from ..render.options import A4LayoutOptions
from ..render.render_service import PublicationRenderService
from .entity_service import CorrectableEntity, CorrectableGlyph
from .musicxml_patch import apply_candidate_selections, apply_deletions


@dataclass(frozen=True, slots=True)
class CorrectionArtifacts:
    working_musicxml: str
    jianpu_text: str
    text_anchors: tuple[TextAnchor, ...]
    text_hash: str
    svg_paths: tuple[Path, ...]
    applied_candidate_selections: dict[str, str]


class CorrectionService:
    def __init__(
        self,
        render_service: PublicationRenderService | None = None,
    ) -> None:
        self.render_service = render_service or PublicationRenderService()

    def correct(
        self,
        original_musicxml: str,
        deleted_source_ids: list[str],
        entities: dict[str, CorrectableEntity],
        options: ConversionOptionsDTO,
        output_dir: Path,
        candidate_selections: dict[str, str] | None = None,
        text_attachments: list[SourceTextAttachment] | None = None,
        glyphs: dict[str, CorrectableGlyph] | None = None,
        *,
        document_state: DocumentState | None = None,
        source_tempos_only: bool = False,
        reset_source_tempo: bool = False,
    ) -> CorrectionArtifacts:
        working_xml = apply_deletions(
            original_musicxml,
            deleted_source_ids,
            entities,
            glyphs or {},
            document_state=document_state,
        )
        applied_candidate_selections: dict[str, str] = {}
        working_xml = apply_candidate_selections(
            working_xml,
            candidate_selections or {},
            entities,
            glyphs or {},
            applied_out=applied_candidate_selections,
            document_state=document_state,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        musicxml_path = output_dir / "corrected.musicxml"
        musicxml_path.write_text(working_xml, encoding="utf-8")

        scores = musicxml_path_to_scores(
            musicxml_path,
            target_key=options.target_key,
            instrument_profile=normalize_instrument_profile(options.instrument_profile),
            document_state=document_state,
        )
        attachments = text_attachments or []
        apply_ocr_score_metadata(scores, attachments, document_state=document_state)
        document_title = _document_title(options, attachments, scores)
        if document_title:
            for score in scores:
                score.title = document_title

        document = scores_to_jianpu_document(
            scores,
            accidental_mode=options.accidental_mode,
            polyphony_mode=options.polyphony_mode,
            source_tempos_only=source_tempos_only,
            page=PageWriteOptions(reset_source_tempo=reset_source_tempo),
        )
        render_scores = [
            score_with_accidental_mode(
                score,
                accidental_mode=options.accidental_mode,
            )
            for score in (
                preserve_voice_scores(scores)
                if options.polyphony_mode == "preserve"
                else scores
            )
        ]
        rendered_pages = self.render_service.render_scores_a4_svg_pages(
            render_scores,
            output_dir / "corrected.svg",
            title=document_title,
            measure_number_mode=options.measure_number_mode,
            layout=A4LayoutOptions.from_request(options),
        )
        return CorrectionArtifacts(
            working_musicxml=working_xml,
            applied_candidate_selections=applied_candidate_selections,
            jianpu_text=document.text,
            text_anchors=tuple(document.anchors),
            text_hash=document.text_hash,
            svg_paths=tuple(Path(page.path) for page in rendered_pages),
        )


def _document_title(
    options: ConversionOptionsDTO,
    attachments: list[SourceTextAttachment],
    scores: list[JianpuScore],
) -> str | None:
    if options.title and options.title.strip():
        return options.title.strip()
    attachment_title = next(
        (
            attachment.text.strip()
            for attachment in attachments
            if attachment.role == "title" and attachment.text.strip()
        ),
        "",
    )
    if attachment_title:
        return attachment_title
    return scores[0].title if scores and scores[0].title else None
