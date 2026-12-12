"""从引擎输出读取阶段进度与叠加图事件，未识别的日志不影响任务。"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from ...models.tasks.entities import OmrObservation, OmrObserver

_OMR_STAGE_NAMES = {
    "LOAD": "加载谱面图片",
    "BINARY": "图像二值化",
    "SCALE": "计算谱线间距",
    "GRID": "定位五线和小节线",
    "HEADERS": "识别谱号、调号和拍号",
    "STEM_SEEDS": "查找符干候选",
    "BEAMS": "识别连梁",
    "LEDGERS": "识别加线",
    "HEADS": "识别符头",
    "STEMS": "连接符干和符头",
    "REDUCTION": "筛除冲突候选",
    "CUE_BEAMS": "识别小音符连梁",
    "TEXTS": "识别谱面文字",
    "MEASURES": "划分小节",
    "CHORDS": "组合和弦",
    "CURVES": "识别圆滑线和连结线",
    "SYMBOLS": "识别其余音乐符号",
    "LINKS": "关联音乐符号",
    "RHYTHMS": "计算小节节奏",
    "PAGE": "连接整页谱面",
}


# The pipeline assigns the Audiveris phase 10–45. Advance on observed
# milestones because the engine does not report a time estimate for each step.
_OMR_STEPS = tuple(stage for stage in _OMR_STAGE_NAMES if stage != "TEXTS")


def _omr_step_progress(stage: str, *, completed: bool = False) -> int | None:
    if stage not in _OMR_STEPS:
        return None
    elapsed_steps = _OMR_STEPS.index(stage) + int(completed)
    return 10 + round(35 * elapsed_steps / len(_OMR_STEPS))


_OVERLAY_EVENT = re.compile(
    r"^SCORE_TRANS_OVERLAY (GRID|HEADERS|BEAMS|HEADS|STEMS|CURVES|SYMBOLS|RHYTHMS) (live-overlay-\1-\d+\.png)$"
)


_STEP_EVENT = re.compile(r"StepMonitoring.*\|\s*([A-Z_]+)\s*$")


_STEP_DONE_EVENT = re.compile(r"^SCORE_TRANS_STEP_DONE ([A-Z_]+)$")


def _observe_audiveris(
    output_dir: Path, observer: OmrObserver
) -> Callable[[str], None]:
    def observe(line: str) -> None:
        if overlay := _OVERLAY_EVENT.fullmatch(line):
            observer(
                OmrObservation(
                    overlay[1],
                    _OMR_STAGE_NAMES[overlay[1]] + "完成",
                    overlay_path=output_dir / overlay[2],
                    progress=_omr_step_progress(overlay[1], completed=True),
                )
            )
        elif (done := _STEP_DONE_EVENT.fullmatch(line)) and done[1] in _OMR_STAGE_NAMES:
            observer(
                OmrObservation(
                    done[1] + "_done",
                    _OMR_STAGE_NAMES[done[1]] + "完成",
                    progress=_omr_step_progress(done[1], completed=True),
                )
            )
        elif (step := _STEP_EVENT.search(line)) and step[1] in _OMR_STAGE_NAMES:
            observer(
                OmrObservation(
                    step[1],
                    _OMR_STAGE_NAMES[step[1]],
                    progress=_omr_step_progress(step[1]),
                )
            )
        elif "Loaded image #" in line:
            observer(OmrObservation("image_loaded", "已加载识别图片"))
        elif " exported to " in line and "ScoreExporter" in line:
            observer(OmrObservation("musicxml", "已导出 MusicXML"))

    return observe


_AUdiveris_STAGE_BY_CLASS = {
    "MultipleRestsBuilder": "多小节休止符",
    "BeamsStep": "连音线",
    "ClefBuilder": "谱号",
    "KeyBuilder": "调号",
    "TimeBuilder": "拍号",
    "TimeColumn": "拍号",
    "StemSeedsStep": "符干",
    "ChordBuilder": "和弦",
    "SlurBuilder": "连奏线",
    "NoteStep": "音符",
    "SymbolsStep": "符号",
}


_AUdiveris_LOW_INTERLINE_RE = re.compile(
    r"too low interline value of\s*(\d+)\s*pixels", re.IGNORECASE
)


_AUdiveris_NPE_CLASS_RE = re.compile(r"at org\.audiveris\.omr\..*?\((\w+)\.java:")


_AUDIVERIS_STEP_TIMEOUT_RE = re.compile(r"Timeout (\d+) seconds for step ([A-Z_]+)")


def _summarize_audiveris_failure(stdout: str, stderr: str, output_dir: Path) -> str:
    """把 Audiveris 的原始输出提炼成一句人话。

    优先级：低分辨率 > 阶段超时 > 内部错误(定位阶段) > 转换未完成 > 通用兜底。
    末尾附上 .log 文件路径（若存在）供进阶排查。
    """
    blob = f"{stdout}\n{stderr}"

    log_hint = ""
    logs = sorted(
        output_dir.glob("*.log"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if logs:
        log_hint = f"\n完整日志：{logs[0]}"

    low = _AUdiveris_LOW_INTERLINE_RE.search(blob)
    if low:
        return (
            f"谱面分辨率过低（行间距仅 {low.group(1)} 像素），"
            f"请在设置中调高「最小长边像素」后重试。{log_hint}"
        )

    timeout = _AUDIVERIS_STEP_TIMEOUT_RE.search(blob)
    if timeout:
        seconds, step = timeout.groups()
        stage = "符头识别（HEADS）" if step == "HEADS" else step
        return (
            f"Audiveris 在「{stage}」阶段达到 {seconds} 秒时限。"
            f"可在工具设置中调整「识别超时上限」后重试。{log_hint}"
        )

    if "NullPointerException" in blob:
        stage = "识别"
        for m in _AUdiveris_NPE_CLASS_RE.finditer(blob):
            if m.group(1) in _AUdiveris_STAGE_BY_CLASS:
                stage = _AUdiveris_STAGE_BY_CLASS[m.group(1)]
                break
        return (
            f"识别引擎在「{stage}」阶段内部出错，可能是该页谱面存在引擎无法处理的结构。"
            f"可尝试改用 AI 转录，或对该页单独处理。{log_hint}"
        )

    if "Could not export since transcription did not complete successfully" in blob:
        return (
            "谱面转换未完成，Audiveris 无法导出 MusicXML。"
            f"可尝试改用 AI 转录。{log_hint}"
        )

    return f"Audiveris 执行失败，请查看完整日志定位原因。{log_hint}"
