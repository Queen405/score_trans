from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from score_trans.api.app import create_app
from score_trans.domain.parse.validation.diagnostics import (
    validate_jianpu_document,
    validate_jianpu_text,
)
from score_trans.domain.parse.jianpu_text import parse_jianpu_score, parse_jianpu_scores


def test_validate_jianpu_text_returns_all_invalid_tokens() -> None:
    text = "1=C\n4/4\n1 45 2 89 |"

    diagnostics = validate_jianpu_text(text)

    assert [(item.line, item.column, item.start, item.end) for item in diagnostics] == [
        (3, 3, 10, 12),
        (3, 8, 15, 17),
    ]
    assert all(item.severity == "error" for item in diagnostics)
    assert "不支持的简谱 token：45" in diagnostics[0].message
    assert "不支持的简谱 token：89" in diagnostics[1].message


def test_overfull_lane_at_ending_start_does_not_orphan_the_valid_close() -> None:
    diagnostics = validate_jianpu_text(
        "4/4\n{1.} w1 2 & w3 |\nw4 | {~.}\nw5 |",
        check_measure_durations=True,
    )
    errors = [item.message for item in diagnostics if item.severity == "error"]
    assert len(errors) == 1
    assert errors[0].startswith("第 1 声线超拍")


def test_overfull_lane_before_endings_does_not_shift_part_alignment() -> None:
    text = (
        '// @part 1 name="A"\n4/4\nw1 2 & w3 | {1.} w2 | {~.} w3 |\n'
        '// @part 2 name="B"\n4/4\nw1 | {1.} w2 | {~.} w3 |'
    )
    diagnostics = validate_jianpu_text(text, check_measure_durations=True)
    errors = [item.message for item in diagnostics if item.severity == "error"]
    assert len(errors) == 1
    assert errors[0].startswith("第 1 声线超拍")


def test_validate_jianpu_text_uses_utf16_offsets_for_selection() -> None:
    text = "title=🎵乐谱\n1=C\n4/4\n45 |"

    diagnostics = validate_jianpu_text(text)

    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert (diagnostic.line, diagnostic.column) == (4, 1)
    assert text.encode("utf-16-le")[: diagnostic.start * 2].decode("utf-16-le") == (
        "title=🎵乐谱\n1=C\n4/4\n"
    )
    assert diagnostic.end - diagnostic.start == 2


def test_validate_jianpu_text_stops_after_structural_error() -> None:
    diagnostics = validate_jianpu_text("1=C\n4/4\n$$ 45 89 |")

    assert len(diagnostics) == 1
    assert "连音组不能为空" in diagnostics[0].message


def test_validate_wrapped_tuplet_reports_missing_closing_dollar() -> None:
    diagnostics = validate_jianpu_text("1=C\n4/4\n($12 |")

    assert len(diagnostics) == 1
    assert diagnostics[0].line == 3
    assert "连音组缺少结束标记 $" in diagnostics[0].message


def test_validate_jianpu_text_accepts_valid_score() -> None:
    assert validate_jianpu_text("1=C\n4/4\n1 2 3 4 |") == []


def test_validate_jianpu_text_accepts_ending_houses() -> None:
    assert (
        validate_jianpu_text("1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1' h2' ||")
        == []
    )


def test_validate_ending_marker_mid_measure_reports_position() -> None:
    diagnostics = validate_jianpu_text("1=C\n4/4\n1 2 {1.} 3 4 |")

    assert len(diagnostics) == 1
    assert diagnostics[0].severity == "error"
    assert (diagnostics[0].line, diagnostics[0].column) == (3, 5)
    assert "必须写在小节第一个音符之前" in diagnostics[0].message


def test_validate_ending_duplicate_number_reports_position() -> None:
    diagnostics = validate_jianpu_text("{1.} 1 2 3 4 | {1.} 2 3 4 5 |")

    assert len(diagnostics) == 1
    assert (diagnostics[0].line, diagnostics[0].column) == (1, 16)
    assert "同一反复组内重复" in diagnostics[0].message


def test_validate_ending_close_without_open_house() -> None:
    diagnostics = validate_jianpu_text("{.} 1 2 3 4 |")

    assert len(diagnostics) == 1
    assert "没有开着的房子" in diagnostics[0].message


def test_validate_ending_malformed_brace() -> None:
    diagnostics = validate_jianpu_text("{x.} 1 2 3 4 |")

    assert len(diagnostics) == 1
    assert "房子标记格式无效" in diagnostics[0].message


def test_validate_warns_on_repeat_inside_ending_house() -> None:
    diagnostics = validate_jianpu_text(
        "1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 | |: 1 2 3 4 :| {2.} 7 1' 2' 1' |"
    )

    warnings = [item for item in diagnostics if item.severity == "warning"]
    assert warnings
    assert "跳房子" in warnings[0].message
    assert warnings[0].measure == "3"


def test_timed_lyric_overflow_is_an_error_and_summary_counts_words() -> None:
    client = TestClient(create_app(auth_disabled=True))

    response = client.post(
        "/syntax/validate",
        json={"jianpu_text": "1=C\n4/4\n1 2 3 4 |\n/L: w春 q眠/"},
    )

    assert response.status_code == 200
    assert response.json()["lyrics"] == [
        {
            "verse": 1,
            "words": 2,
        }
    ]
    assert any(
        item["severity"] == "error"
        and item["column"] == 8
        and item["message"]["key"] == "diagnostic.lyricOut"
        for item in response.json()["diagnostics"]
    )


def test_slash_lyric_block_is_reported_by_validation() -> None:
    client = TestClient(create_app(auth_disabled=True))

    response = client.post(
        "/syntax/validate",
        json={"jianpu_text": "1=C\n4/4\n1 2 3 4 |\n/L: 春 风 雨 云 雪/"},
    )

    assert response.json()["lyrics"][0]["words"] == 5
    assert response.json()["diagnostics"]


@pytest.mark.parametrize(
    "lyric_text, message",
    [
        ("1 2 3 4 | /L: 一 二/", "单独写在一行"),
        ("/L: 一/\n/L: 二/", "只允许一个"),
        # W2：结束符改为 `/L:` 后第一个独立 `/`，其后内容报"结束后不能有内容"。
        ("/L: 一 / 二/", "结束符 / 后不能有内容"),
        ("/L: 一/二/", "结束符 / 后不能有内容"),
        # 块内的 `//` 不是结束符，命中保留符号检查。
        ("/L: 一 // 注释\n二/", "不能包含保留符号"),
        ("L: 一 二", "旧歌词语法已移除"),
        ("L2: 一 二", "旧歌词语法已移除"),
    ],
)
def test_lyric_block_shape_and_removed_legacy_syntax(lyric_text, message) -> None:
    assert any(
        message in item.message
        for item in validate_jianpu_text(f"1=C\n4/4\n1 2 3 4 |\n{lyric_text}")
    )


def test_lyric_block_spans_multiple_lines() -> None:
    # W2：歌词块可跨行，换行等同空白，小节仍由 | 划分。
    score = parse_jianpu_score(
        "1=C\n4/4\n1 2 3 4 | 5 6 7 1 |\n/L: 一 二 三 四 |\n五 六 七 一/"
    )

    assert [
        [event.lyric for event in measure.events if event.kind == "note"]
        for measure in score.measures
    ] == [["一", "二", "三", "四"], ["五", "六", "七", "一"]]


def test_lyric_block_newline_is_plain_whitespace() -> None:
    # W2：小节中段的换行不改变词项归属；& 歌词流同样可跨行。
    score = parse_jianpu_score(
        "1=C\n4/4\n1 2 | 3 4 |\n/L: 一\n二 & A\nB | 三\n四 & C\nD/"
    )

    assert [
        [event.lyric for event in measure.events if event.kind == "note"]
        for measure in score.measures
    ] == [["一", "二"], ["三", "四"]]
    assert [
        [event.lyrics.get(2) for event in measure.events if event.kind == "note"]
        for measure in score.measures
    ] == [["A", "B"], ["C", "D"]]


def test_lyric_block_multiline_unterminated_and_trailing_content() -> None:
    unterminated = validate_jianpu_text("1=C\n4/4\n1 2 3 4 |\n/L: 一 二\n三 四")
    assert any("歌词块缺少结束符" in item.message for item in unterminated)

    # 未闭合块后接注释行仍报缺少结束符（`//` 不会被误认为结束符）。
    with_comment = validate_jianpu_text("1=C\n4/4\n1 2 3 4 |\n/L: 一 二\n// 注释")
    assert any("歌词块缺少结束符" in item.message for item in with_comment)

    trailing = validate_jianpu_text("1=C\n4/4\n1 2 3 4 |\n/L: 一 二 |\n三 四/ 多余")
    assert any("结束符 / 后不能有内容" in item.message for item in trailing)


def test_lyric_block_multiline_errors_anchor_to_actual_line() -> None:
    # W2：多行块的内容错误锚定到出错小节/词的实际行列，而非 /L: 行。
    lane_mismatch = validate_jianpu_text(
        "1=C\n4/4\n1 2 | 3 4 |\n/L: 一 二 & A B |\n三 四/"
    )
    lane_errors = [item for item in lane_mismatch if "& 分隔流" in item.message]
    assert [(item.line, item.column) for item in lane_errors] == [(5, 1)]

    missing_word = validate_jianpu_text("1=C\n4/4\n1 2 | 3 4 |\n/L: 一 二 |\n三 q/")
    word_errors = [
        item for item in missing_word if "时值前缀后缺少歌词" in item.message
    ]
    assert [(item.line, item.column) for item in word_errors] == [(5, 3)]


def test_lyric_block_multiline_in_multi_part_document() -> None:
    # W2：多声部文档中每个声部段可各自携带多行歌词块（按段解析路径）。
    score_a, score_b = parse_jianpu_scores(
        '// @page 1 name="p1"\n'
        '// @part 1 name="a"\n'
        "1 2 | 3 4 |\n"
        "/L: 一 二 |\n三 四/\n"
        '// @part 2 name="b"\n'
        "5 6 | 7 1 |\n"
        "/L: 五 六 |\n七 一/"
    )

    assert [
        [event.lyric for event in measure.events if event.kind == "note"]
        for measure in score_a.measures
    ] == [["一", "二"], ["三", "四"]]
    assert [
        [event.lyric for event in measure.events if event.kind == "note"]
        for measure in score_b.measures
    ] == [["五", "六"], ["七", "一"]]


def test_syntax_checks_lyrics_in_each_part_against_its_own_measures() -> None:
    text = (
        '// @page 1\n// @part 1 name="Soprano"\n1=Eb\n3/4\nh1. |\n/L: h{Sing} now/\n'
        '// @part 2 name="Alto"\nh5. |\n/L: h{One} more time/\n'
    )

    diagnostics, summaries, warnings = validate_jianpu_document(
        text, check_measure_durations=True
    )
    assert warnings == []
    assert [summary.words for summary in summaries] == [2, 3]
    assert [(item.line, item.measure, item.severity) for item in diagnostics] == [
        (9, "1", "error")
    ]
    assert text[diagnostics[0].start : diagnostics[0].end] == "time"


@pytest.mark.parametrize("check_measure_durations", [False, True])
def test_syntax_accepts_valid_grace_notes_and_long_trill(
    check_measure_durations: bool,
) -> None:
    text = "1=C\n4/4\n^q{2,#3} 1 ^h{2,3'} 2 ^rl ^q{1,} 3 ^re 4 |"
    assert (
        validate_jianpu_text(text, check_measure_durations=check_measure_durations)
        == []
    )
    bad = validate_jianpu_text(
        text.replace("^q{2,#3}", "^q{,2}"),
        check_measure_durations=check_measure_durations,
    )
    assert "倚音不能为空" in bad[0].message


@pytest.mark.parametrize(
    "change",
    ["tempo=80\n5 6 7 1 |", "tempo=80 5 6 7 1 |"],
)
def test_validate_jianpu_text_accepts_measure_level_tempo(change: str) -> None:
    text = f"tempo=120\n1=C\n4/4\n1 2 3 4 |\n{change}"

    assert validate_jianpu_text(text) == []


def test_validate_jianpu_text_keeps_measure_duration_check_disabled_by_default() -> (
    None
):
    assert validate_jianpu_text("1=C\n4/4\n1 2 3 |") == []


def test_validate_jianpu_text_reports_measure_duration_warnings_when_enabled() -> None:
    text = "1=C\n4/4\n1 2 3 | 1 2 3 4 5 ||"

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    assert [
        (item.severity, item.line, item.column, item.message) for item in diagnostics
    ] == [
        ("warning", 3, 1, "少拍：实际 3 拍，目标 4 拍"),
        ("warning", 3, 9, "超拍：实际 5 拍，目标 4 拍"),
    ]
    assert [item.measure for item in diagnostics] == ["1", "2"]
    assert [
        text.encode("utf-16-le")[item.start * 2 : item.end * 2].decode("utf-16-le")
        for item in diagnostics
    ] == [
        "1 2 3 |",
        "1 2 3 4 5 ||",
    ]


def test_validate_jianpu_text_keeps_duration_warnings_after_unrelated_syntax_error() -> (
    None
):
    text = "1=C\n4/4\n45 1 2 | 1 2 3 4 5 |"

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    assert [(item.severity, item.message) for item in diagnostics] == [
        (
            "error",
            "不支持的简谱 token：45，请使用 1-7、0、#1、qs1、q1、[1+3+5] 等新语法",
        ),
        ("warning", "超拍：实际 5 拍，目标 4 拍"),
    ]
    warning = diagnostics[1]
    assert (
        text.encode("utf-16-le")[warning.start * 2 : warning.end * 2].decode(
            "utf-16-le"
        )
        == "1 2 3 4 5 |"
    )


def test_validate_jianpu_text_keeps_duration_warnings_after_contextual_error() -> None:
    text = "1=C\n4/4\n1 2 1=G 3 4 | 1 2 3 4 5 |"

    diagnostics = validate_jianpu_text(text, check_measure_durations=True)

    assert [(item.severity, item.message) for item in diagnostics] == [
        (
            "error",
            "调号 1=G 必须写在该小节音符之前，不能写在音符后面。"
            "请把调号移到小节开头或紧跟在小节线 | 之后。",
        ),
        ("warning", "超拍：实际 5 拍，目标 4 拍"),
    ]
