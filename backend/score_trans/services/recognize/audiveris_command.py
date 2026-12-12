"""检查 Java 和内存配置并构造 Audiveris 参数。分离可执行文件和用户参数。"""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from urllib.parse import urlparse

from ...models.common.errors import ExternalToolError
from ...models.common.messages import technical
from ...models.common.paths import java_binary_name
from ...models.settings.config import ToolConfig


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
