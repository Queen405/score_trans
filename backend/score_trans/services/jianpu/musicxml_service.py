from __future__ import annotations

from uuid import uuid4

from ...domain.jianpu import parse_jianpu_musicxml_scores
from ...domain.write.musicxml import scores_to_musicxml
from ..files.file_service import FileService
from ..files.upload_service import UploadService


def try_save_manual_jianpu_musicxml(
    text: str, fallback_title: str, uploads: UploadService
) -> tuple[str, str, str] | None:
    try:
        scores = parse_jianpu_musicxml_scores(text)
    except ValueError:
        # Drafts may contain incomplete source, including invalid page markers.
        return None
    if not any(measure.events for score in scores for measure in score.measures):
        return None
    title = next((score.title for score in scores if score.title), None)
    title = title or fallback_title or "未命名简谱"
    musicxml = scores_to_musicxml(scores, title=title)
    path = uploads.base_dir / f"{uuid4().hex}.musicxml"
    try:
        FileService().write_text(path, musicxml)
        return title, musicxml, uploads.register(path)
    finally:
        path.unlink(missing_ok=True)
