"""模型输出的分谱、跨页与多行歌词必须能直接进入工作区。"""

from __future__ import annotations

from pathlib import Path

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.services.ai.core.schemas import VisionPageResult
from score_trans.services.ai.providers.mock import MockVisionJianpuProvider
from score_trans.services.ai.transcription import (
    AiTranscriptionService,
    merge_page_jianpu_texts,
)

HANDS = '1=C\n4/4\n// @part 1 name="右手"\n1 2 3 4 |\n// @part 2 name="左手"\n5 6 7 1 |'


@pytest.mark.parametrize("normalize", [True, False])
@pytest.mark.parametrize(
    "text", [HANDS, "// @page 1\n" + HANDS + "\n// @page 2\n" + HANDS]
)
def test_transcription_preserves_parts(
    tmp_path: Path, text: str, normalize: bool
) -> None:
    provider = MockVisionJianpuProvider([VisionPageResult(jianpu_text=text)])
    result = AiTranscriptionService(provider).transcribe(
        tmp_path / "image.png", tmp_path, render_dpi=100, normalize=normalize
    )
    assert result.warnings == []
    for value in (result.pages[0].jianpu_text, result.merged_jianpu_text):
        parts = parse_jianpu_parts(value)
        assert [
            (
                p.part_name,
                len(p.score.measures),
                p.score.measures[0].events[0].pitches[0].degree,
            )
            for p in parts
        ] == [("右手", 1, 1), ("左手", 1, 5)] * (2 if "@page" in text else 1)


def test_join_page_boundaries_and_preserve_names() -> None:
    merged = merge_page_jianpu_texts([HANDS, '// @page 1 name="B.png"\n' + HANDS])
    assert '// @page 2 name="B.png"' in merged
    assert [p.page_index for p in parse_jianpu_parts(merged)] == [0, 0, 1, 1]
