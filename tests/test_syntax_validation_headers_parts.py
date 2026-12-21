from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.domain.parse.validation.diagnostics import (
    validate_jianpu_document,
    validate_jianpu_text,
)
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores


def test_validate_jianpu_text_reports_compact_tuplet_member_after_marks() -> None:
    text = "1=C\n4/4\n$^>19$ |"

    diagnostics = validate_jianpu_text(text)

    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.end > diagnostic.start > 0
    selected = text.encode("utf-16-le")[diagnostic.start * 2 : diagnostic.end * 2]
    assert selected.decode("utf-16-le") == "19"


# ---------------------------------------------------------------------------
# 多页文档按页校验各分谱小节数，跨页继承页眉声明并连续编号。
# ---------------------------------------------------------------------------


def test_page_grouped_measure_counts_accept_multi_page_single_part() -> None:
    # 用例 A：单声部两页。每页的小节数天然不同，不应再误报「小节数量不一致」。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="旋律"\n'
        "1=C\n4/4\n"
        "1 2 3 4 | 5 6 7 1' |\n"
        "2 3 4 5 |\n"
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="旋律"\n'
        "1=C\n4/4\n"
        "3 4 5 6 | 7 1' 2' 3' |\n"
    )

    assert validate_jianpu_text(text, check_measure_durations=True) == []


def test_page_header_config_belongs_to_next_page_part() -> None:
    # 用例 B：第 2 页的调号/拍号写在 @part 之前，且第 1 页末小节已收尾。
    # 2/4 必须作用于第 2 页（3 4 | 恰好 2 拍），而不是被吞进第 1 页声部。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="A"\n'
        "1=C\n4/4\n"
        "1 2 3 4 |\n"
        '// @page 2 name="p2.png"\n'
        "1=C\n2/4\n"
        '// @part 1 name="A"\n'
        "3 4 | 5 6 |\n"
    )

    assert validate_jianpu_text(text, check_measure_durations=True) == []
    scores = parse_jianpu_scores(text)
    assert (scores[1].beats, scores[1].beat_type) == (2, 4)


def test_page_header_config_after_unterminated_measure() -> None:
    # 用例 C：第 2 页配置写在 @part 之前，且第 1 页末小节没有小节线。
    # 不应误报「调号必须写在该小节音符之前」。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="旋律"\n'
        "1=C\n4/4\n"
        "1 2 3 4 | 5 6 7 1'\n"
        '// @page 2 name="p2.png"\n'
        "1=C\n4/4\n"
        '// @part 1 name="旋律"\n'
        "2 3 4 5 |\n"
    )

    assert validate_jianpu_text(text, check_measure_durations=True) == []


def test_cross_page_measure_numbers_are_continuous() -> None:
    # 用例 G：第 1 页每声部 1 小节 → 第 2 页起始号 = 2；
    # 左手第 2 页的第 2/3 小节 → 连续号 3/4。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="右手"\n'
        "1=C\n4/4\n"
        "1 2 3 4 |\n"
        '// @part 2 name="左手"\n'
        "1=C\n4/4\n"
        "w1 w1 |\n"
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="右手"\n'
        "1=C\n4/4\n"
        "2 3 4 5 |\n"
        '// @part 2 name="左手"\n'
        "1=C\n4/4\n"
        "w3 w4 |\n"
        "5 6 7 8 | 1 2 99 |\n"
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [
        d
        for d in diagnostics
        if d.severity == "error" and "各声部小节数量不一致" not in d.message
    ]

    assert [(d.line, d.measure) for d in errors] == [(19, "3"), (19, "4")]
    warnings = [d for d in diagnostics if d.severity == "warning"]
    # 警告侧与错误侧同一套号：第 2 页左手的超拍小节是连续号 2。
    duration_warnings = [d for d in warnings if "超拍" in d.message]
    assert [d.measure for d in duration_warnings] == ["1", "2"]


def test_page_without_part_marker_is_reported() -> None:
    # F6：用了 @part 的文档里，某页缺 @part 不应静默并入上一页声部，应报错。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="A"\n'
        "1=C\n4/4\n"
        "1 2 3 4 |\n"
        '// @page 2 name="p2.png"\n'
        "1=C\n4/4\n"
        "2 3 4 5 |\n"
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    assert any("缺少分谱标记" in d.message and d.line == 6 for d in diagnostics)


def test_unmarked_single_voice_preserves_pages() -> None:
    text = (
        '// @page 1 name="p1.png"\n'
        "1=C\n4/4\n"
        "1 2 3 4 |\n"
        '// @page 2 name="p2.png"\n'
        "2 3 4 5 |\n"
    )

    assert validate_jianpu_text(text, check_measure_durations=True) == []
    scores = parse_jianpu_scores(text)
    assert [
        (s.page_index, s.page_input_file_name, len(s.measures)) for s in scores
    ] == [
        (0, "p1.png", 1),
        (1, "p2.png", 1),
    ]


def test_measure_numbers_respect_forward_repeat_in_error_report() -> None:
    # T8：段内 forward 反复 `*3` 应让下一个小节占正确的连续号。
    # 1 2 3 4 *3 占号 1-3，5 6 7 8 是 display 4；8 应报第 4 小节。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="A"\n'
        "1=C\n4/4\n"
        "1 2 3 4 *3 | 5 6 7 8 |\n"
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [d for d in diagnostics if d.severity == "error"]

    assert [(d.line, d.measure) for d in errors] == [(5, "4")]


def test_measure_numbers_respect_backward_repeat_in_error_report() -> None:
    # T8：段内 backward `*2` 覆盖上一小节反复次数；8 应报第 3 小节。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="A"\n'
        "1=C\n4/4\n"
        "1 2 3 4 | *2 5 6 7 8 |\n"
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [d for d in diagnostics if d.severity == "error"]

    assert [(d.line, d.measure) for d in errors] == [(5, "3")]


def test_measure_numbers_swallow_empty_bar_after_repeat_end() -> None:
    # T8：`:|` 之后的空 `|` 被吞掉不占号；8 应报第 2 小节。
    text = "1=C\n4/4\n|: 1 2 3 4 :| | 5 6 7 8 |"

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [d for d in diagnostics if d.severity == "error"]

    assert [(d.line, d.measure) for d in errors] == [(3, "2")]


def test_part_measure_count_mismatch_reports_first_missing_measure() -> None:
    # 多声部不一致错误应携带第一个缺失小节的显示号与文案提示。
    text = (
        '// @part 1 name="a"\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n'
        '// @part 2 name="b"\n1=C\n4/4\n1 2 3 4 |'
    )

    diagnostics = validate_jianpu_text(text)

    assert len(diagnostics) == 1
    assert diagnostics[0].measure == "2"
    assert "（b从第 2 小节起缺失）" in diagnostics[0].message


def test_part_measure_count_mismatch_uses_continuous_number_across_pages() -> None:
    # W1：第 1 页各声部 1 小节 → 第 2 页 base=2；左手缺 1 小节 → 第 3 小节起缺失。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n'
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    mismatch = [d for d in diagnostics if "各声部小节数量不一致" in d.message]
    assert len(mismatch) == 1
    assert mismatch[0].measure == "3"
    assert "（左手从第 3 小节起缺失）" in mismatch[0].message


def test_part_measure_count_mismatch_with_equal_span_has_no_measure_hint() -> None:
    # W1：反复结构使小节「数量」不同但占位相同（1 小节 ×2 vs 2 小节），
    # 不存在缺失小节，不填 measure、不追加提示。
    text = (
        '// @part 1 name="a"\n1=C\n4/4\n1 2 3 4 *2 |\n'
        '// @part 2 name="b"\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n'
    )

    diagnostics = validate_jianpu_text(text)

    mismatch = [d for d in diagnostics if "各声部小节数量不一致" in d.message]
    assert len(mismatch) == 1
    assert mismatch[0].measure is None
    assert "起缺失" not in mismatch[0].message


def test_lyric_measure_overflow_reports_first_orphan_measure() -> None:
    # W1：歌词小节数超过谱面时，measure 指向第一个无对应谱面的歌词小节。
    text = "1=C\n4/4\n1 2 3 4 |\n/L: 一 | 二 三/\n"

    diagnostics = validate_jianpu_text(text)

    overflow = [d for d in diagnostics if "歌词小节数不能超过谱面小节数" in d.message]
    assert len(overflow) == 1
    assert overflow[0].measure == "2"


def test_lyric_measure_overflow_uses_continuous_number_in_multi_page() -> None:
    # W1：多页文档歌词溢出，measure 为按页连续显示号（第 2 页 base=2，
    # 左手 1 小节 → 第一个溢出的歌词小节是显示号 3，而非段内局部号 2）。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n/L: 一 | 二/\n'
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    overflow = [d for d in diagnostics if "歌词小节数不能超过谱面小节数" in d.message]
    assert len(overflow) == 1
    assert overflow[0].measure == "3"


def test_round_two_part_errors_use_continuous_display_measure_numbers() -> None:
    # W1 顺带修复：第二轮按声部分段解析的 token 错误（掩码歌词块后暴露的
    # 非法字符）曾透传段内局部号；第 2 页 base=2，局部 2/3 → 显示号 3/4。
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="右手"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="左手"\n1=C\n4/4\n1 2 3 4 |\n/L: 一 | 二/\n'
    )

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [d for d in diagnostics if "不支持的简谱 token" in d.message]

    assert [d.measure for d in errors] == ["3", "4"]


def test_structural_diagnostics_keep_measure_empty() -> None:
    # W1：标记格式/歌词块形状/文档头配置类错误属于结构级问题，保持 measure 为空。
    cases = [
        "1=C\n// @part 1\n1 2 3 4 |\n",  # 分谱标记格式无效
        "1=C\n4/4\n1 2 3 4 |\n/L: 歌词没有结束\n",  # 歌词块缺少结束符
        '// @part 1 name="a"\n1=C\n0/4\n1 2 3 4 |\n',  # 拍号无效
        '// @part 1 name="a"\n1=C\ninstrument=xyz\n1 2 3 4 |\n',  # instrument 无效
        "1=C\n4/4\n1 2 3 4 |\nL: 旧歌词语法\n",  # 旧 L: 语法
    ]

    for text in cases:
        diagnostics = validate_jianpu_text(text, check_measure_durations=True)
        assert diagnostics, text
        # 首条诊断即结构级错误本身；开启时值检查后，掩码可能暴露后续
        # 内容级 token 错误（携带小节号属正常），不在本用例断言范围内。
        assert diagnostics[0].measure is None, text


def test_multi_part_ending_mismatch_is_a_located_syntax_error() -> None:
    first_measures = " | ".join(["w1"] * 9 + ["{1.} w1 ||"])
    other_measures = " | ".join(["w2"] * 9 + ["w2 ||"])
    text = (
        '// @part 1 name="lead"\n1=C\n4/4\n'
        + first_measures
        + '\n// @part 2 name="bass"\n1=C\n4/4\n'
        + other_measures
    )

    diagnostics = validate_jianpu_text(text)

    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.severity == "error"
    assert diagnostic.message == "第 10 小节各声部的跳房子标记不一致"
    assert diagnostic.measure == "10"
    assert diagnostic.line == 4
    assert text[diagnostic.start : diagnostic.end] == "{1.}"
    assert diagnostic.end > diagnostic.start

    client = TestClient(create_app(auth_disabled=True))
    response = client.post("/syntax/validate", json={"jianpu_text": text})
    assert response.status_code == 200
    assert (
        response.json()["diagnostics"][0]["message"]
        == diagnostic.description.model_dump()
    )
    assert response.json()["diagnostics"][0]["measure"] == "10"


def test_multi_part_matching_endings_do_not_produce_syntax_errors() -> None:
    measures = " | ".join(["w1"] * 9 + ["{1.} w1 ||"])
    text = (
        '// @part 1 name="lead"\n1=C\n4/4\n'
        + measures
        + '\n// @part 2 name="bass"\n1=C\n4/4\n'
        + measures
    )

    assert validate_jianpu_text(text) == []


def test_combined_validation_reuses_parts_for_numbering_and_lyrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from score_trans.domain.parse import jianpu_text as parser

    text = (
        '// @page 1\n// @part 1 name="A"\n1=C\n3/4\n1 2 3 |\n/L: 一 二 三/\n'
        '// @page 2\n// @part 1 name="A"\n1 2 3 |\n/L: 四 五 六/\n'
    )
    calls = []
    original = parser.parse_jianpu_score

    def counted(text, **kwargs):
        calls.append(text)
        return original(text, **kwargs)

    monkeypatch.setattr(parser, "parse_jianpu_score", counted)
    diagnostics, lyrics, warnings = validate_jianpu_document(
        text, check_measure_durations=True
    )
    assert diagnostics == warnings == []
    assert [line.words for line in lyrics] == [3, 3]
    assert len(calls) == 2  # each source part parsed once, including lyric checks


def test_validation_retries_reuse_unchanged_parts_and_keep_coordinates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from score_trans.domain.parse import jianpu_text as parser

    text = (
        '// @page 1\n// @part 1 name="A"\n4/4\nw1 |\n'
        '// @page 2\n// @part 1 name="A"\nw1 2 & w3 |\nw2 3 & w4 |\n'
        '// @page 3\n// @part 1 name="A"\nw1 |\n'
    )
    calls = []
    original = parser.parse_jianpu_score

    def counted(text, **kwargs):
        calls.append(text)
        return original(text, **kwargs)

    monkeypatch.setattr(parser, "parse_jianpu_score", counted)
    diagnostics, _, _ = validate_jianpu_document(text, check_measure_durations=True)
    assert [(item.line, item.measure, item.severity) for item in diagnostics] == [
        (7, "2", "error"),
        (8, "3", "error"),
    ]
    assert [
        text.encode("utf-16-le")[item.start * 2 : item.end * 2].decode("utf-16-le")
        for item in diagnostics
    ] == ["w1 2 & w3 |", "w2 3 & w4 |"]
    assert (
        sum(part == "4/4\nw1 |\n" for part in calls) == 2
    )  # strict and standalone count estimation use different ending policies


def test_validation_cache_distinguishes_inherited_meter() -> None:
    from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document

    text = (
        '// @page 1\n// @part 1 name="A"\n3/4\n1 2 3 |\n'
        '// @page 2\n// @part 1 name="A"\n1 2 3 |\n'
        '// @page 3\n// @part 1 name="A"\n4/4\n1 2 3 4 |\n'
        '// @page 4\n// @part 1 name="A"\n1 2 3 |\n'
    )
    diagnostics, _, _ = validate_jianpu_document(text, check_measure_durations=True)
    assert [(item.measure, item.message) for item in diagnostics] == [
        ("4", "少拍：实际 3 拍，目标 4 拍")
    ]


@pytest.mark.parametrize(
    "offset, codepoint, row_col, line_start",
    [
        (0, 0, (1, 1), 0),
        (3, 3, (2, 1), 3),
        (4, 4, (2, 2), 3),
        (5, 4, (2, 2), 3),
        (7, 6, (3, 1), 7),
        (100, 7, (3, 2), 7),
    ],
)
def test_validation_position_index_tracks_utf16_and_crlf(
    offset: int, codepoint: int, row_col: tuple[int, int], line_start: int
) -> None:
    from score_trans.domain.parse.notation_types import _TextPositionIndex

    index = _TextPositionIndex("a\r\n🎵中\nx")
    assert index.codepoint(offset) == codepoint
    assert index.line_column(offset) == row_col
    assert index.line_start(offset) == line_start
