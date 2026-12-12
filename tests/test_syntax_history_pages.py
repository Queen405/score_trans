"""识别失败页不能破坏后续页面的校验边界。"""

from __future__ import annotations

import pytest
from score_trans.domain.parse import jianpu_text
from score_trans.domain.parse.diagnostics import validate_jianpu_document
from score_trans.domain.parse.notation_types import JianpuSyntaxError


def _page(number: int, body: str = "") -> str:
    marker = f'// @page {number} name="分谱🎵{number}.png"\n'
    return marker + (f'// @part 1 name="A"\n{body}\n' if body else "")


def test_failed_history_pages_are_reported_once_without_reparsing(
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
    assert [d.description.key for d in diagnostics] == ["diagnostic.missingPart"] * 4
    assert [d.description.params["page"] for d in diagnostics] == sorted(gaps)
    assert calls <= 2
    # 原文仍应被严格解析拒绝，容错处理只发生在诊断阶段。
    with pytest.raises(JianpuSyntaxError, match="缺少分谱"):
        jianpu_text.parse_jianpu_scores(text)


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
    assert len(diagnostics) == 4
    assert sum(d.description.key == "diagnostic.missingPart" for d in diagnostics) == 2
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
    assert [d.description.key for d in diagnostics] == ["diagnostic.missingPart"]
    assert [line.words for line in lyrics] == [4]
    diagnostics, _, _ = validate_jianpu_document(
        text + _page(3, "BAD 2 3 4 |"), check_measure_durations=duration_check
    )
    assert any(
        d.description.key == "diagnostic.token" and d.line == 8 for d in diagnostics
    )
    assert any(d.description.key == "diagnostic.missingPart" for d in diagnostics)
