"""调度 Audiveris 识别和低分辨率重试，复用同一份输入与进度观察器。"""

from __future__ import annotations

import os
from contextlib import ExitStack, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from ...models.common.errors import ExternalToolError
from ...models.common.messages import msg
from ...utils.installation import java_binary_name
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import OmrObservation, OmrObserver
from ..engines.java_paths import launcher_directory
from .audiveris_command import _audiveris_args, _java_env, _validated_max_heap
from .audiveris_events import (
    _observe_audiveris,
    _recognition_failure,
)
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
from .movements import _select_musicxml_output
from .process import _run

_RESCALE_MIN_EDGE_FALLBACK = 2500


_RESCALE_MAX_PIXELS_FALLBACK = 20_000_000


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


def _launcher_args(
    paths: ExitStack,
    audiveris_path: Path,
    config: ToolConfig,
    env: dict[str, str] | None,
) -> list[str]:
    lib = paths.enter_context(launcher_directory(audiveris_path.parent, jars_only=True))
    java = java_binary_name()
    if config.java_home:
        home = paths.enter_context(launcher_directory(Path(config.java_home).resolve()))
        java = str(home / "bin" / java)
        if env is not None:
            env["JAVA_HOME"] = str(home)
            env["PATH"] = str(home / "bin") + os.pathsep + env["PATH"]
    return [
        java,
        f"-Xmx{_validated_max_heap(config)}",
        "--add-exports=java.desktop/sun.awt.image=ALL-UNNAMED",
        "--enable-native-access=ALL-UNNAMED",
        "-Djava.awt.headless=true",
        "-Dfile.encoding=UTF-8",
        "--disable-@files",
        "-cp",
        str(lib / "*"),
        "Audiveris",
    ]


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
    with preview_output as preview_dir, ExitStack() as paths:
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
            args = _launcher_args(paths, audiveris_path, config, env)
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


def _max_pixels_or_default(config: ToolConfig) -> int:
    raw = (config.audiveris_max_pixel_count or "").strip()
    if not raw.isdigit():
        return _RESCALE_MAX_PIXELS_FALLBACK
    value = int(raw)
    return value
