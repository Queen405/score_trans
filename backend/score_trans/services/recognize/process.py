"""非流式命令只收集结果。实时识别必须同时排空标准输出和错误流。"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ...models.common.errors import ExternalToolError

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
        directory = str(cwd) if cwd else None
        if on_line is not None:
            completed = _run_streaming(args, directory, env, on_line)
        else:
            completed = subprocess.run(
                args,
                cwd=directory,
                env=env,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
    except FileNotFoundError as exc:
        raise ExternalToolError(f"找不到外部程序：{args[0]}") from exc
    except PermissionError as exc:
        raise ExternalToolError(
            f"无法执行外部程序（权限被拒绝或路径无效）：{args[0]}\n"
            f"请检查设置中的路径是否正确。"
        ) from exc
    except subprocess.CalledProcessError as exc:
        raise _command_failure(args, exc) from exc
    return CommandResult(args=args, stdout=completed.stdout, stderr=completed.stderr)


def _command_failure(
    args: list[str], exc: subprocess.CalledProcessError
) -> ExternalToolError:
    stderr = exc.stderr or ""
    stdout = exc.stdout or ""
    _logger.error(
        "External tool failed (exit %s): %s\nstdout:\n%s\nstderr:\n%s",
        exc.returncode,
        " ".join(args),
        stdout,
        stderr,
    )
    return ExternalToolError(
        "外部程序执行失败，请查看完整日志定位原因。",
        stdout=stdout,
        stderr=stderr,
    )


def _run_streaming(
    args: list[str],
    cwd: str | None,
    env: dict[str, str] | None,
    on_line: Callable[[str], None],
) -> subprocess.CompletedProcess[str]:
    with subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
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
        result.check_returncode()
        return result
