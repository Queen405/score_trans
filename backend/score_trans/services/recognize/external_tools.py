from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from zipfile import BadZipFile

from ...domain.parse.musicxml import read_musicxml_text
from ...models.common.errors import ExternalToolError
from ...models.common.messages import LocalizedMessage, msg, redact_detail, technical
from ...models.common.paths import java_binary_name
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import OmrObservation, OmrObserver
from ...utils.safe_xml import UnsafeXmlError, safe_xml_fromstring
from .image_preprocess import (
    binarize_score_for_omr,
    ensure_max_pixel_count,
    ensure_min_resolution,
    is_pdf,
    is_raster_image,
    max_pixel_budget,
    parse_low_interline,
    retry_scale_from_interline,
    upscale_by_factor,
)

_MOVEMENT_STEM_PATTERN = re.compile(
    r"^(?P<base>.+)\.mvt(?P<number>\d+)$", re.IGNORECASE
)

_RESCALE_MIN_EDGE_FALLBACK = 2500
_RESCALE_MAX_PIXELS_FALLBACK = 20_000_000

_logger = logging.getLogger(__name__)


@dataclass(slots=True)
class CommandResult:
    args: list[str]
    stdout: str
    stderr: str


def _run(
    args: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    *,
    on_line: Callable[[str], None] | None = None,
) -> CommandResult:
    try:
        runner = subprocess.run if on_line is None else _run_streaming
        stream_options = {} if on_line is None else {"on_line": on_line}
        completed = runner(
            args,
            cwd=str(cwd) if cwd else None,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            **stream_options,
        )
    except FileNotFoundError as exc:
        raise ExternalToolError(f"找不到外部程序：{args[0]}") from exc
    except PermissionError as exc:
        raise ExternalToolError(
            f"无法执行外部程序（权限被拒绝或路径无效）：{args[0]}\n"
            f"请检查设置中的路径是否正确。"
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr or ""
        stdout = exc.stdout or ""
        _logger.error(
            "External tool failed (exit %s): %s\nstdout:\n%s\nstderr:\n%s",
            exc.returncode,
            " ".join(args),
            stdout,
            stderr,
        )
        raise ExternalToolError(
            "外部程序执行失败，请查看完整日志定位原因。",
            stdout=stdout,
            stderr=stderr,
        ) from exc
    return CommandResult(args=args, stdout=completed.stdout, stderr=completed.stderr)


def _run_streaming(
    args: list[str],
    *,
    check: bool,
    capture_output: bool,
    on_line: Callable[[str], None],
    **kwargs,
) -> subprocess.CompletedProcess[str]:
    with subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs
    ) as proc:
        assert proc.stdout is not None and proc.stderr is not None

        def read_stdout() -> str:
            lines = []
            for line in proc.stdout:
                lines.append(line)
                try:
                    on_line(line.rstrip())
                except Exception:
                    _logger.warning(
                        "Could not process live Audiveris output", exc_info=True
                    )
            return "".join(lines)

        with ThreadPoolExecutor(1) as pool:
            error_output = pool.submit(proc.stderr.read)
            stdout = read_stdout()
            result = subprocess.CompletedProcess(
                args, proc.wait(), stdout, error_output.result()
            )
        if check:
            result.check_returncode()
        return result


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


def recognize_with_audiveris(
    input_file: Path,
    output_dir: Path,
    config: ToolConfig,
    *,
    observer: OmrObserver | None = None,
) -> Path:
    input_file = input_file.resolve()
    if is_pdf(input_file):
        raise ExternalToolError("请先将 PDF 拆分为图片，再使用 Audiveris 识别。")

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if observer is not None:
        observer(OmrObservation("preprocessing", msg("progress.preprocess")))
    effective_input, _preprocessed_path = _apply_preventive_upscale(
        input_file, output_dir, config
    )

    run_options = {"observer": observer} if observer is not None else {}
    try:
        _run_audiveris(effective_input, output_dir, config, **run_options)
    except ExternalToolError as first_error:
        retry_path = _maybe_retry_after_low_interline(
            first_error, effective_input, output_dir, config
        )
        if retry_path is None:
            raise _recognition_failure(first_error, output_dir) from first_error
        if observer is not None:
            observer(OmrObservation("retry", msg("progress.retry")))
        try:
            _run_audiveris(retry_path, output_dir, config, **run_options)
        except ExternalToolError as retry_error:
            raise _recognition_failure(retry_error, output_dir) from retry_error
        effective_input = retry_path

    return _select_musicxml_output(output_dir, effective_input)


def _run_audiveris(
    input_file: Path,
    output_dir: Path,
    config: ToolConfig,
    *,
    observer: OmrObserver | None = None,
) -> None:
    audiveris_path = Path(config.audiveris_path)
    input_file = input_file.resolve()
    output_dir = output_dir.resolve()
    env = _java_env(config)
    preview_output = (
        TemporaryDirectory(prefix="score-trans-live-omr-")
        if observer is not None
        else nullcontext()
    )
    with preview_output as preview_dir:
        run_options = {}
        if observer is not None:
            if env is None:
                env = os.environ.copy()
            env["SCORE_TRANS_LIVE_OVERLAY_DIR"] = preview_dir
            run_options["on_line"] = _observe_audiveris(Path(preview_dir), observer)
        audiveris_args = _audiveris_args(input_file, output_dir, config)
        if audiveris_path.suffix.lower() == ".jar":
            if not audiveris_path.is_file():
                raise ExternalToolError(f"找不到 Audiveris 运行文件：{audiveris_path}")
            audiveris_path = audiveris_path.resolve()
            java = (
                str(Path(config.java_home).resolve() / "bin" / java_binary_name())
                if config.java_home
                else java_binary_name()
            )
            args = [
                java,
                f"-Xmx{_validated_max_heap(config)}",
                "--add-exports=java.desktop/sun.awt.image=ALL-UNNAMED",
                "--enable-native-access=ALL-UNNAMED",
                "-Djava.awt.headless=true",
                "-Dfile.encoding=UTF-8",
                "--disable-@files",
                "-cp",
                str(audiveris_path.parent / "*"),
                "Audiveris",
            ]
            if any("\n" in arg or "\r" in arg for arg in audiveris_args):
                raise ExternalToolError("Audiveris 参数不能包含换行符。")
            output_dir.mkdir(parents=True, exist_ok=True)
            # Windows' Java launcher can replace non-ACP characters with '?'. Let
            # args4j read UTF-8 itself, one argument per line (no shell quoting).
            with TemporaryDirectory(
                prefix=".audiveris-args-", dir=output_dir
            ) as temporary:
                argfile = Path(temporary) / "arguments.txt"
                argfile.write_text("\n".join(audiveris_args) + "\n", encoding="utf-8")
                # cwd is passed through CreateProcessW, so even a Unicode output
                # directory needs only an ASCII relative argument-file name here.
                _run(
                    [*args, f"@{argfile.relative_to(output_dir)}"],
                    cwd=output_dir,
                    env=env,
                    **run_options,
                )
        elif audiveris_path.name.lower() in {"gradlew", "gradlew.bat"}:
            args = [
                str(audiveris_path),
                "--no-daemon",
                *(["--console=plain"] if observer is not None else []),
                ":app:run",
                f"-PcmdLineArgs={','.join(audiveris_args)}",
                f"-PaudiverisMaxHeap={_validated_max_heap(config)}",
            ]
            _run(args, cwd=audiveris_path.parent, env=env, **run_options)
        else:
            args = [config.audiveris_path or "audiveris", *audiveris_args]
            _run(args, env=env, **run_options)


def _select_musicxml_output(output_dir: Path, input_file: Path) -> Path:
    candidates = (
        sorted(output_dir.rglob("*.musicxml"))
        + sorted(output_dir.rglob("*.mxl"))
        + sorted(output_dir.rglob("*.xml"))
    )
    if not candidates:
        raise ExternalToolError("Audiveris 已执行，但没有找到 MusicXML 输出文件。")
    movement_group = _select_movement_group(candidates, input_file.stem)
    if movement_group is not None and len(movement_group) > 1:
        base_name, movements = movement_group
        merged_path = movements[0].parent / f"{base_name}.musicxml"
        _merge_movement_musicxml(movements, merged_path)
        return merged_path
    return candidates[0]


def _apply_preventive_upscale(
    input_file: Path, output_dir: Path, config: ToolConfig
) -> tuple[Path, Path | None]:
    if not is_raster_image(input_file):
        return input_file, None
    max_pixels = _max_pixels_or_default(config)
    preprocess_max_pixels = max_pixel_budget(max_pixels)
    effective_input = input_file
    preprocessed_path: Path | None = None
    try:
        normalized = binarize_score_for_omr(
            input_file,
            output_dir,
            threshold=config.audiveris_binarization_threshold,
        )
    except (OSError, ValueError):
        normalized = None
    if normalized is not None:
        effective_input = normalized
        preprocessed_path = normalized
    if max_pixels > 0:
        try:
            downscaled = ensure_max_pixel_count(
                effective_input,
                output_dir,
                max_pixels=max_pixels,
            )
        except (OSError, ValueError):
            downscaled = None
        if downscaled is not None:
            # 缩小已经损失了部分细节；即使长边低于目标值，也不能紧接着
            # 再放大一次，否则只会进行第二次重采样而不会增加有效信息。
            return downscaled, downscaled

    if not getattr(config, "audiveris_auto_upscale", True):
        return effective_input, preprocessed_path

    min_edge = getattr(config, "audiveris_min_image_edge", _RESCALE_MIN_EDGE_FALLBACK)
    try:
        upscaled = ensure_min_resolution(
            effective_input,
            output_dir,
            min_edge=min_edge,
            max_pixels=preprocess_max_pixels,
        )
    except Exception:
        return effective_input, preprocessed_path
    if upscaled is None:
        return effective_input, preprocessed_path
    return upscaled, upscaled


def _maybe_retry_after_low_interline(
    error: ExternalToolError,
    input_file: Path,
    output_dir: Path,
    config: ToolConfig,
) -> Path | None:
    if not getattr(config, "audiveris_auto_upscale", True):
        return None
    if not is_raster_image(input_file):
        return None
    raw_output = (error.stdout or "") + "\n" + (error.stderr or "")
    measured = parse_low_interline(raw_output)
    if measured is None or measured <= 0:
        return None
    factor = retry_scale_from_interline(measured)
    if factor <= 1.0:
        return None
    max_pixels = _max_pixels_or_default(config)
    preprocess_max_pixels = max_pixel_budget(max_pixels)
    try:
        return upscale_by_factor(
            input_file,
            output_dir,
            factor=factor,
            max_pixels=preprocess_max_pixels,
        )
    except Exception:
        return None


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


def _recognition_failure(
    error: ExternalToolError, output_dir: Path
) -> ExternalToolError:
    if not error.stdout and not error.stderr:
        return ExternalToolError(str(error), localized=error.localized)
    summary, description = _summarize_audiveris_failure(
        error.stdout or "", error.stderr or "", output_dir
    )
    detail = redact_detail((error.stderr or error.stdout or "").strip())
    description = LocalizedMessage(
        key=description.key,
        params=description.params,
        detail=summary + "\n" + detail[-3000:],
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


def _max_pixels_or_default(config: ToolConfig) -> int:
    raw = (config.audiveris_max_pixel_count or "").strip()
    if not raw.isdigit():
        return _RESCALE_MAX_PIXELS_FALLBACK
    value = int(raw)
    return value


def _select_movement_group(
    candidates: list[Path], input_stem: str
) -> tuple[str, list[Path]] | None:
    groups: dict[tuple[Path, str], dict[int, Path]] = {}
    for candidate in candidates:
        match = _MOVEMENT_STEM_PATTERN.fullmatch(candidate.stem)
        if match is None:
            continue
        key = (candidate.parent, match.group("base"))
        number = int(match.group("number"))
        groups.setdefault(key, {}).setdefault(number, candidate)

    if not groups:
        return None

    matching_input = [
        (key, movements)
        for key, movements in groups.items()
        if key[1].casefold() == input_stem.casefold()
    ]
    choices = matching_input or list(groups.items())
    (_parent, base_name), indexed_movements = max(
        choices,
        key=lambda item: (
            len(item[1]),
            item[0][1].casefold(),
            str(item[0][0]).casefold(),
        ),
    )
    return base_name, [
        indexed_movements[number] for number in sorted(indexed_movements)
    ]


def _merge_movement_musicxml(movements: list[Path], output_path: Path) -> None:
    try:
        roots = [
            safe_xml_fromstring(
                read_musicxml_text(movement),
                source=movement.name,
            )
            for movement in movements
        ]
    except (
        BadZipFile,
        ET.ParseError,
        KeyError,
        OSError,
        StopIteration,
        UnicodeError,
        UnsafeXmlError,
    ) as exc:
        raise ExternalToolError(f"无法读取 Audiveris 乐章输出：{exc}") from exc

    for movement, root in zip(movements, roots, strict=True):
        if _local_name(root.tag) != "score-partwise":
            raise ExternalToolError(
                f"Audiveris 乐章输出格式不受支持：{movement.name} 不是 score-partwise。"
            )

    merged_root = roots[0]
    target_parts = _child_parts(merged_root)
    for movement, source_root in zip(movements[1:], roots[1:], strict=True):
        source_parts = _child_parts(source_root)
        if len(source_parts) != len(target_parts):
            raise ExternalToolError(
                f"无法合并 Audiveris 乐章 {movement.name}：声部数量不一致。"
            )
        target_parts_by_id = {
            part_id: part
            for part in target_parts
            if (part_id := part.get("id")) is not None
        }
        for index, source_part in enumerate(source_parts):
            source_id = source_part.get("id")
            target_part = (
                target_parts_by_id.get(source_id)
                if source_id is not None
                else target_parts[index]
            )
            if target_part is None:
                raise ExternalToolError(
                    f"无法合并 Audiveris 乐章 {movement.name}："
                    f"找不到声部 {source_id!r}。"
                )
            for child in source_part:
                if _local_name(child.tag) == "measure":
                    target_part.append(child)

    namespace = _namespace(merged_root.tag)
    if namespace:
        ET.register_namespace("", namespace)
    ET.indent(merged_root, space="  ")
    ET.ElementTree(merged_root).write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )


def _child_parts(root: ET.Element) -> list[ET.Element]:
    return [child for child in root if _local_name(child.tag) == "part"]


def _namespace(tag: str) -> str:
    if tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if tag.startswith("{") else tag


def _audiveris_args(
    input_file: Path, output_dir: Path, config: ToolConfig
) -> list[str]:
    args = ["-batch"]
    if config.audiveris_step.strip():
        args.extend(["-step", config.audiveris_step.strip()])
    if config.audiveris_force:
        args.append("-force")
    if config.audiveris_save:
        args.append("-save")
    if config.audiveris_swap:
        args.append("-swap")
    if config.audiveris_transcribe:
        args.append("-transcribe")
    if config.audiveris_sheets.strip():
        args.extend(["-sheets", config.audiveris_sheets.strip()])
    for constant in _merged_audiveris_constants(config):
        args.extend(["-constant", constant])
    args.extend(_split_extra_args(config.audiveris_extra_args))
    args.extend(
        [
            "-export",
            "-score-trans-overlay",
            "-output",
            str(output_dir),
            str(input_file),
        ]
    )
    return args


def _split_audiveris_constants(raw: str) -> list[str]:
    return [item.strip() for item in raw.replace("\n", ";").split(";") if item.strip()]


def _validated_max_pixel_count(config: ToolConfig) -> str:
    value = config.audiveris_max_pixel_count.strip()
    if not value:
        return ""
    if not value.isdigit():
        raise ExternalToolError(
            f"SCORE_TRANS_AUDIVERIS_MAX_PIXEL_COUNT 值无效："
            f"{config.audiveris_max_pixel_count!r}。需为非负整数（0 表示不限制）。"
        )
    return value


_MAX_PIXEL_COUNT_QNAME = "org.audiveris.omr.step.LoadStep.maxPixelCount"
_SCAN_EXTRA_CANDIDATES_QNAME = (
    "org.audiveris.omr.sheet.note.NoteHeadsBuilder.scanExtraCandidates"
)
_STEP_TIMEOUT_QNAME = "org.audiveris.omr.Main.sheetStepTimeOut"
_IMPLICIT_TUPLETS_QNAME = "org.audiveris.omr.sheet.ProcessingSwitches.implicitTuplets"


def _merged_audiveris_constants(config: ToolConfig) -> list[str]:
    settings = {
        _MAX_PIXEL_COUNT_QNAME: _validated_max_pixel_count(config),
        _SCAN_EXTRA_CANDIDATES_QNAME: str(
            config.audiveris_scan_extra_candidates
        ).lower(),
        _STEP_TIMEOUT_QNAME: str(config.audiveris_step_timeout_seconds),
    }
    managed_names = {key.rsplit(".", 1)[-1].casefold() for key in settings}
    constants = [
        entry
        for entry in _split_audiveris_constants(config.audiveris_constants)
        if entry.split("=", 1)[0].strip().rsplit(".", 1)[-1].casefold()
        not in managed_names
    ]
    if not any(_is_implicit_tuplets_entry(c) for c in constants):
        constants.append(f"{_IMPLICIT_TUPLETS_QNAME}=true")
    constants.extend(f"{key}={value}" for key, value in settings.items() if value)
    return constants


def _is_implicit_tuplets_entry(entry: str) -> bool:
    key = entry.split("=", 1)[0].strip().casefold()
    return key == _IMPLICIT_TUPLETS_QNAME.casefold()


def _split_extra_args(raw: str) -> list[str]:
    if not raw.strip():
        return []
    try:
        return shlex.split(raw)
    except ValueError as exc:
        raise ExternalToolError(
            "SCORE_TRANS_AUDIVERIS_EXTRA_ARGS 格式错误，请检查引号是否成对。"
        ) from exc


_VALID_HEAPS = {"1g", "2g", "3g", "4g"}


def _validated_max_heap(config: ToolConfig) -> str:
    heap = config.audiveris_max_heap.strip().lower()
    if heap not in _VALID_HEAPS:
        raise ExternalToolError(
            f"SCORE_TRANS_AUDIVERIS_MAX_HEAP 值无效：{config.audiveris_max_heap!r}。"
            f"可选值：{', '.join(sorted(_VALID_HEAPS))}。"
        )
    return heap


def _java_env(config: ToolConfig) -> dict[str, str] | None:
    if not config.java_home:
        return None
    java_home = Path(config.java_home)
    java_exe = java_home / "bin" / java_binary_name()
    if not java_exe.exists():
        raise ExternalToolError(
            f"配置的 Java 路径无效：{java_home}",
            localized=technical("issue.java", str(java_home)),
        )
    env = os.environ.copy()
    env["JAVA_HOME"] = str(java_home)
    env["PATH"] = str(java_home / "bin") + os.pathsep + env.get("PATH", "")
    _apply_java_proxy_options(env)
    return env


def _apply_java_proxy_options(env: dict[str, str]) -> None:
    proxy_url = (
        env.get("https_proxy")
        or env.get("HTTPS_PROXY")
        or env.get("http_proxy")
        or env.get("HTTP_PROXY")
    )
    if not proxy_url:
        return

    parsed = urlparse(proxy_url if "://" in proxy_url else f"http://{proxy_url}")
    if not parsed.hostname or not parsed.port:
        return

    proxy_options = (
        f"-Dhttp.proxyHost={parsed.hostname} -Dhttp.proxyPort={parsed.port} "
        f"-Dhttps.proxyHost={parsed.hostname} -Dhttps.proxyPort={parsed.port}"
    )
    current = env.get("JAVA_TOOL_OPTIONS", "")
    if "-Dhttp.proxyHost" not in current and "-Dhttps.proxyHost" not in current:
        env["JAVA_TOOL_OPTIONS"] = f"{current} {proxy_options}".strip()
