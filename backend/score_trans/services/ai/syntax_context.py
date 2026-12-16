from __future__ import annotations

import json
import re
from collections.abc import Iterator

from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.parse.document.section_markers import jianpu_page_spans
from ...models.syntax.schemas import SyntaxDiagnostic
from ..syntax.validator import SyntaxValidator

MAX_JIANPU_CONTEXT_CHARS = 12000
_MAX_DIAGNOSTICS = 20
_FENCE = re.compile(r"^[ \t]{0,3}(\x60{3,})[ \t]*([^\s\x60]*)[ \t]*\r?$", re.MULTILINE)
_THINK_BLOCK = re.compile(r"<think>[\s\S]*?(</think>(?:\r?\n\r?\n)?|\Z)", re.IGNORECASE)
_KEY_LINE = re.compile(r"^[ \t]*1[ \t]*=[^\r\n]+\r?$", re.MULTILINE)
_METER_LINE = re.compile(r"^[ \t]*\d+[ \t]*/[ \t]*\d+[ \t]*\r?$", re.MULTILINE)


def _jianpu_blocks(
    content: str, *, assistant_reply: bool = False
) -> Iterator[tuple[str, int]]:
    """Yield Jianpu score text and the width of any missing closing fence."""
    fence_width = 0
    language = ""
    start = 0
    for match in _FENCE.finditer(content):
        fence, fence_language = match.groups()
        if not fence_width:
            fence_width = len(fence)
            language = fence_language.lower()
            if assistant_reply and not language:
                previous_lines = content[: match.start()].rstrip().rsplit("\n", 1)
                if previous_lines[-1].strip().lower() == "jianpu":
                    language = "jianpu"
            start = match.end() + 1
        elif not fence_language and len(fence) >= fence_width:
            score = content[start : match.start()]
            if language == "jianpu" or (
                assistant_reply
                and language in {"", "text"}
                and _KEY_LINE.search(score)
                and _METER_LINE.search(score)
            ):
                yield score, 0
            fence_width = 0
    if fence_width and language == "jianpu":
        yield content[start:], fence_width


def _diagnostics(text: str) -> list[SyntaxDiagnostic]:
    validator = SyntaxValidator()
    diagnostics, _, lyric_diagnostics = validator.validate_document(
        text, check_measure_durations=True
    )
    return sorted(
        {item.id: item for item in (*diagnostics, *lyric_diagnostics)}.values(),
        key=lambda item: (item.severity != "error", item.line, item.column),
    )


def _diagnostic_context(diagnostics: list[SyntaxDiagnostic]) -> dict[str, object]:
    return {
        "诊断总数": len(diagnostics),
        "诊断": [
            {
                "行": item.line,
                "列": item.column,
                "小节": item.measure,
                "级别": "错误" if item.severity == "error" else "警告",
                "说明": item.message[:500],
            }
            for item in diagnostics[:_MAX_DIAGNOSTICS]
        ],
    }


def _utf16_offset(text: str, end: int) -> int:
    return len(text[:end].encode("utf-16-le")) // 2


def _page_meter_and_key(text: str, start: int, end: int) -> str | None:
    try:
        parts = parse_jianpu_parts(text)
    except ValueError:
        return None
    for part in parts:
        for measure in part.score.measures:
            offset = measure.source_start_utf16
            if offset is not None and start <= offset < end:
                return f"1={measure.target_key}，{measure.beats_per_measure}/{measure.beat_type}"
    return None


def _score_context(text: str, page_number: int | None) -> dict[str, object]:
    text = text.lstrip("\ufeff")
    scope = f"第 {page_number} 页" if page_number is not None else "当前简谱"
    if not text.strip():
        return {"范围": scope, "状态": "当前简谱为空"}
    start, body, end = 0, 0, len(text)
    prefix = ""
    if page_number is not None:
        try:
            spans = jianpu_page_spans(text)
            if page_number < 1:
                raise ValueError("无效的页号")
            start, body, end = spans[page_number - 1]
        except (IndexError, ValueError):
            return {"范围": scope, "状态": "无法定位该页，未附带简谱"}
        if page_number == 1:
            prefix = text[:start]
            start = 0

    selected = (prefix + text[body:end]).rstrip()
    if not selected.strip():
        return {"范围": scope, "状态": "该页简谱为空"}

    report: dict[str, object] = {
        "范围": scope,
        "简谱": selected,
    }
    if len(selected) > MAX_JIANPU_CONTEXT_CHARS:
        cutoff = selected.rfind("\n", 0, MAX_JIANPU_CONTEXT_CHARS + 1)
        if cutoff < 0:
            report.pop("简谱")
            report["状态"] = "首行过长，未附带简谱"
            return report
        report["简谱"] = selected[:cutoff]
        report["状态"] = "正文仅附带开头的完整行，程序诊断也仅显示该范围"
        end = body + cutoff - len(prefix) if cutoff >= len(prefix) else cutoff

    start_utf16, end_utf16 = _utf16_offset(text, start), _utf16_offset(text, end)
    diagnostics = _diagnostics(text)
    in_scope = [
        item
        for item in diagnostics
        if start_utf16 <= item.start < end_utf16 and item.end <= end_utf16
    ]
    report.update(_diagnostic_context(in_scope))
    if page_number is not None:
        body_line = text.count("\n", 0, body) + 1
        line_basis = f"原文档行号，页正文从第 {body_line} 行开始，省略分页标记"
        if prefix.strip():
            line_basis += "，附有分页标记之前的曲头"
        report["行号基准"] = line_basis
        meter_and_key = _page_meter_and_key(text, start_utf16, end_utf16)
        if meter_and_key:
            report["页首生效调拍"] = meter_and_key
    return report


def prepare_question(
    message: str, jianpu_text: str | None, page_number: int | None
) -> str:
    sections = []
    if jianpu_text is not None:
        report = _score_context(jianpu_text, page_number)
        sections.append(
            "【当前工作台简谱文本】\n【简谱及程序检查结果（JSON 数据）】\n"
            f"{json.dumps(report, ensure_ascii=False)}"
        )
    for index, (score, unfinished) in enumerate(_jianpu_blocks(message), start=1):
        if not unfinished and score.strip():
            report = _diagnostic_context(_diagnostics(score))
            sections.append(
                f"【用户粘贴的简谱块 {index} 的程序检查结果】\n"
                f"{json.dumps(report, ensure_ascii=False)}"
            )
    if not sections:
        return message
    return "\n\n---\n".join((*sections, f"【用户问题】\n{message}"))


def reply_validation_note(content: str) -> str:
    checks = []
    closing_fence = ""
    thinking_blocks = list(_THINK_BLOCK.finditer(content))
    visible = _THINK_BLOCK.sub("", content) if thinking_blocks else content
    for index, (score, unfinished) in enumerate(
        _jianpu_blocks(visible, assistant_reply=True), start=1
    ):
        if unfinished:
            closing_fence = "\n" + chr(96) * unfinished
        if unfinished or not score.strip():
            checks.append(f"第 {index} 段简谱：代码块为空或未闭合，尚不可直接使用。")
            continue
        diagnostics = _diagnostics(score)
        if not diagnostics:
            if any(part.score.measures for part in parse_jianpu_parts(score)):
                checks.append(f"第 {index} 段简谱：通过程序语法、时值和歌词检查。")
            else:
                checks.append(f"第 {index} 段简谱：缺少小节，尚不可直接使用。")
            continue
        errors = sum(item.severity == "error" for item in diagnostics)
        if errors:
            checks.append(
                f"第 {index} 段简谱：有 {errors} 个语法错误，尚不可直接使用。"
            )
        else:
            checks.append(f"第 {index} 段简谱：语法通过，存在时值、歌词或播放警告。")
        for item in diagnostics[:_MAX_DIAGNOSTICS]:
            measure = f"（小节 {item.measure}）" if item.measure is not None else ""
            message = item.message.replace("\n", " ").replace("\r", " ")[:500]
            checks.append(f"- 第 {item.line} 行第 {item.column} 列{measure}：{message}")
        if len(diagnostics) > _MAX_DIAGNOSTICS:
            checks.append(f"另有 {len(diagnostics) - _MAX_DIAGNOSTICS} 条诊断。")
    if not checks:
        return ""
    closing_thought = (
        "</think>\n\n" if thinking_blocks and not thinking_blocks[-1][1] else ""
    )
    return (
        closing_thought + closing_fence + "\n\n### 程序校验\n\n" + "\n\n".join(checks)
    )
