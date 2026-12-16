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


def test_ruan_across_prompts_preview_and_musicxml(tmp_path: Path) -> None:
    from score_trans.dao.ai.chat_dao import AiChatDao
    from score_trans.dao.settings.settings_dao import SettingsDao
    from score_trans.domain.jianpu import jianpu_to_musicxml
    from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
    from score_trans.domain.parse.musicxml import musicxml_to_scores
    from score_trans.services.ai.chat_service import AiChatService
    from score_trans.services.ai.core.prompts import build_jianpu_prompt
    from score_trans.services.render.main import render_live_measure_preview

    text = "instrument=ruan\n1=C\n4/4\n^l 1 2 3 4 |"
    assert validate_jianpu_document(text)[0] == []
    assert render_live_measure_preview(text, text.index("^l")).svg.startswith("<svg")
    score = musicxml_to_scores(jianpu_to_musicxml(text))[0]
    assert score.instrument_profile == "ruan"
    assert [e.pitches[0].degree for e in score.measures[0].events] == [1, 2, 3, 4]
    assert [e.start for e in score.measures[0].events] == [0, 1, 2, 3]
    assert all(e.duration == 1 for e in score.measures[0].events)

    service = AiChatService(
        dao=AiChatDao(tmp_path / "chat.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
    )
    session = service.create_session()
    request = service._build_messages(
        session.id,
        current_user_message="中阮怎么标记？",
        jianpu_text=text,
        workspace_page_number=1,
    )
    assert request[0]["role"] == "system"
    assert "instrument=ruan" in request[0]["content"]
    assert "zhongruan" not in request[0]["content"]
    for compact in (True, False):
        prompt = build_jianpu_prompt(
            target_key="C", title=None, page_index=0, extra_prompt=None, compact=compact
        )
        assert "instrument=ruan" in prompt and "zhongruan" not in prompt
        provider = MockVisionJianpuProvider([VisionPageResult(jianpu_text=text)])
        result = AiTranscriptionService(provider).transcribe(
            tmp_path / "ruan.png", tmp_path, render_dpi=72, instrument_profile="ruan"
        )
        assert not result.warnings
        assert (
            parse_jianpu_parts(result.merged_jianpu_text)[0].score.instrument_profile
            == "ruan"
        )


def test_duration_warning_keeps_part_and_measure_in_localized_message() -> None:
    from score_trans.services.ai.transcription.validation import validate_jianpu_text

    _, warnings = validate_jianpu_text(
        HANDS.replace("5 6 7 1 |", "5 6 7 |"), check_measure_durations=True
    )
    assert [(item.key, item.params) for item in warnings] == [
        (
            "diagnostic.underfull",
            {"actual": "3", "target": "4", "measureNumber": 1, "partNumber": 2},
        )
    ]
