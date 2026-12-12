"""从引擎输出读取阶段进度与叠加图事件，未识别的日志不影响任务。"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from ...models.common.errors import ExternalToolError
from ...models.common.messages import LocalizedMessage, msg, redact_detail
from ...models.tasks.entities import OmrObservation, OmrObserver

_OMR_STAGE_NAMES = (
    "LOAD",
    "BINARY",
    "SCALE",
    "GRID",
    "HEADERS",
    "STEM_SEEDS",
    "BEAMS",
    "LEDGERS",
    "HEADS",
    "STEMS",
    "REDUCTION",
    "CUE_BEAMS",
    "MEASURES",
    "CHORDS",
    "CURVES",
    "SYMBOLS",
    "LINKS",
    "RHYTHMS",
    "PAGE",
    "TEXTS",
)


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
                    msg(f"progress.{overlay[1]}_done"),
                    overlay_path=output_dir / overlay[2],
                    progress=_omr_step_progress(overlay[1], completed=True),
                )
            )
        elif (done := _STEP_DONE_EVENT.fullmatch(line)) and done[1] in _OMR_STAGE_NAMES:
            observer(
                OmrObservation(
                    done[1] + "_done",
                    msg(f"progress.{done[1]}_done"),
                    progress=_omr_step_progress(done[1], completed=True),
                )
            )
        elif (step := _STEP_EVENT.search(line)) and step[1] in _OMR_STAGE_NAMES:
            observer(
                OmrObservation(
                    step[1],
                    msg(f"progress.{step[1]}"),
                    progress=_omr_step_progress(step[1]),
                )
            )
        elif "Loaded image #" in line:
            observer(OmrObservation("image_loaded", msg("progress.imageLoaded")))
        elif " exported to " in line and "ScoreExporter" in line:
            observer(OmrObservation("musicxml", msg("progress.musicXml")))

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


# 导出阶段的连锁异常有时占满日志尾部。只补入已知特征，不复制较早的原始日志行。
_FAILURE_SIGNALS = (
    "OutOfMemoryError",
    "Java heap space",
    "No regularly spaced lines found",
    "Too few black pixels",
    "No system found",
    "too high interline value",
    "SIGraph.computeContextualGrade",
    "RunTable.afterUnmarshal",
    "UnmarshalException",
    "FileSystemAlreadyExistsException",
    "NullPointerException",
)


def _failure_excerpt(error: ExternalToolError) -> str:
    tail = redact_detail((error.stderr or error.stdout or "").strip())[-3000:]
    visible = tail.casefold()
    output = f"{error.stdout or ''}\n{error.stderr or ''}".casefold()
    missing = [
        signal
        for signal in _FAILURE_SIGNALS
        if signal.casefold() in output and signal.casefold() not in visible
    ]
    return "\n".join([*missing, tail])


def _recognition_failure(
    error: ExternalToolError, output_dir: Path
) -> ExternalToolError:
    if not error.stdout and not error.stderr:
        return ExternalToolError(str(error), localized=error.localized)
    summary, description = _summarize_audiveris_failure(
        error.stdout or "", error.stderr or "", output_dir
    )
    description = LocalizedMessage(
        key=description.key,
        params=description.params,
        detail=summary + "\n" + _failure_excerpt(error),
    )
    return ExternalToolError(
        summary, stdout=error.stdout, stderr=error.stderr, localized=description
    )


def _summarize_audiveris_failure(
    stdout: str, stderr: str, output_dir: Path
) -> tuple[str, LocalizedMessage]:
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
        ), msg("issue.resolution", pixels=int(low[1]))

    timeout = _AUDIVERIS_STEP_TIMEOUT_RE.search(blob)
    if timeout:
        seconds, step = timeout.groups()
        stage = "符头识别（HEADS）" if step == "HEADS" else step
        return (
            f"Audiveris 在「{stage}」阶段达到 {seconds} 秒时限。"
            f"可在工具设置中调整「识别超时上限」后重试。{log_hint}"
        ), msg("issue.timeout", seconds=int(seconds), step=step)

    if "NullPointerException" in blob:
        stage = "识别"
        for m in _AUdiveris_NPE_CLASS_RE.finditer(blob):
            if m.group(1) in _AUdiveris_STAGE_BY_CLASS:
                stage = _AUdiveris_STAGE_BY_CLASS[m.group(1)]
                break
        return (
            f"识别引擎在「{stage}」阶段内部出错，可能是该页谱面存在引擎无法处理的结构。"
            f"可尝试改用 AI 转录，或对该页单独处理。{log_hint}"
        ), msg("issue.omrInternal")

    if "Could not export since transcription did not complete successfully" in blob:
        return (
            "谱面转换未完成，Audiveris 无法导出 MusicXML。"
            f"可尝试改用 AI 转录。{log_hint}"
        ), msg("issue.omrExport")

    return f"Audiveris 执行失败，请查看完整日志定位原因。{log_hint}", msg("issue.omr")
