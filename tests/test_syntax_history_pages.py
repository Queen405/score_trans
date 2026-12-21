"""识别失败页不能破坏后续页面的校验边界。"""

from __future__ import annotations

import pytest
from score_trans.domain.parse import jianpu_text
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.notation_types import JianpuSyntaxError


def _page(number: int, body: str = "") -> str:
    marker = f'// @page {number} name="分谱🎵{number}.png"\n'
    return marker + (f'// @part 1 name="A"\n{body}\n' if body else "")


def test_empty_history_pages_are_skipped_without_reparsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gaps = {1, 2, 11, 22}
    text = "".join(_page(n, "" if n in gaps else "w1 |") for n in range(1, 23))
    calls = 0
    parse = jianpu_text.parse_jianpu_parts

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return parse(*args, **kwargs)

    monkeypatch.setattr(jianpu_text, "parse_jianpu_parts", counted)
    diagnostics, _, _ = validate_jianpu_document(text, check_measure_durations=True)
    assert not diagnostics
    assert calls <= 2
    scores = jianpu_text.parse_jianpu_scores(text)
    assert [s.page_index + 1 for s in scores] == [
        i for i in range(1, 23) if i not in gaps
    ]


def test_missing_pages_preserve_later_error_positions_and_inherited_meter() -> None:
    text = (
        _page(1, "1=G\n3/4\ntempo=90\n1 2 3 |")
        + _page(2)
        + _page(3)
        + _page(4, "1 2 3 |\n1 2 |")
        + _page(5, "w1 2 & 3 4 5 |")
    ).replace("\n", "\r\n")
    diagnostics, _, _ = validate_jianpu_document(text, check_measure_durations=True)
    encoded = text.encode("utf-16-le")
    selected = {
        d.description.key: (
            encoded[2 * d.start : 2 * d.end].decode("utf-16-le"),
            d.measure,
        )
        for d in diagnostics
    }
    assert len(diagnostics) == 2
    assert not any(d.description.key == "diagnostic.missingPart" for d in diagnostics)
    assert selected["diagnostic.underfull"] == ("1 2 |", "3")
    assert selected["diagnostic.laneOverflow"] == ("w1 2 & 3 4 5 |", "4")


@pytest.mark.parametrize("duration_check", [True, False])
def test_missing_page_preserves_valid_lyrics_and_later_token_errors(
    duration_check: bool,
) -> None:
    text = _page(1) + _page(2, "1 2 3 4 |\n/L: 春 夏 秋 冬/")
    diagnostics, lyrics, _ = validate_jianpu_document(
        text, check_measure_durations=duration_check
    )
    assert not diagnostics
    assert [line.words for line in lyrics] == [4]
    diagnostics, _, _ = validate_jianpu_document(
        text + _page(3, "BAD 2 3 4 |"), check_measure_durations=duration_check
    )
    assert any(
        d.description.key == "diagnostic.token" and d.line == 8 for d in diagnostics
    )
    assert not any(d.description.key == "diagnostic.missingPart" for d in diagnostics)


def test_skip_empty_parts_but_keep_written_rests_and_source_indices() -> None:
    text = (
        _page(1)
        + '// @part 1 name="Voice"\n'
        + _page(2, "w0 |")
        + '// @part 2 name="Ghost"\n'
        + _page(3)
        + "// 封底\n"
    )
    parts = jianpu_text.parse_jianpu_parts(text)
    assert [(p.page_index, p.part_name) for p in parts] == [(1, "A")]
    assert parts[0].score.page_count == 3
    assert parts[0].score.measures[0].events[0].kind == "rest"
    assert validate_jianpu_document(text)[0] == []


def test_empty_page_with_header_and_unassigned_body() -> None:
    text = _page(1) + "title=总谱\n1=G\n3/4\n" + _page(2, "1 2 3 |")
    assert validate_jianpu_document(text, check_measure_durations=True)[0] == []
    score = jianpu_text.parse_jianpu_scores(text)[0]
    assert (score.title, score.beats, score.source_key) == ("总谱", 3, "G")
    with pytest.raises(JianpuSyntaxError, match="缺少分谱"):
        jianpu_text.parse_jianpu_scores(text + _page(3) + "1 2 3 |")


def test_blank_edges_survive_normalization_and_do_not_export_a_track() -> None:
    from score_trans.domain.jianpu import jianpu_to_musicxml, normalize_jianpu_text

    text = _page(1) + _page(2) + "w0 |\n" + _page(3)
    normalized = normalize_jianpu_text(text)
    assert [p.page_index for p in jianpu_text.parse_jianpu_parts(normalized)] == [1]
    assert normalized.count("// @page") == 3
    assert jianpu_to_musicxml(text).count("<part id=") == 1
    with pytest.raises(ValueError, match="没有可导出"):
        jianpu_to_musicxml(_page(1) + '// @part 1 name="Voice"')
