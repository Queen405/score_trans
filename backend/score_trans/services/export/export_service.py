"""导出服务只选择输出格式。时间轴与轨道状态在每次导出时独立创建。"""

from __future__ import annotations

from pathlib import Path

from ...domain.write.musicxml import scores_to_musicxml
from ...models.playback import PlaybackTextSource
from ...models.score import JianpuScore
from .midi_writer import write_midi


class ExportService:
    def export_midi(self, score: JianpuScore, output_path: Path) -> Path:
        return self.export_midi_scores([score], output_path)

    def export_midi_scores(
        self,
        scores: list[JianpuScore],
        output_path: Path,
        *,
        text_source: PlaybackTextSource | None = None,
        require_playable_notes: bool = False,
    ) -> Path:
        return write_midi(
            scores,
            output_path,
            text_source=text_source,
            require_playable_notes=require_playable_notes,
        )

    def export_musicxml(
        self,
        score: JianpuScore,
        output_path: Path,
        *,
        title: str | None = None,
    ) -> Path:
        return self.export_musicxml_scores(
            [score],
            output_path,
            title=title or score.title,
        )

    def export_musicxml_scores(
        self,
        scores: list[JianpuScore],
        output_path: Path,
        *,
        title: str | None = None,
    ) -> Path:
        first_score = scores[0] if scores else JianpuScore()
        xml_text = scores_to_musicxml(
            scores,
            title=title or first_score.title,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(xml_text, encoding="utf-8")
        return output_path
