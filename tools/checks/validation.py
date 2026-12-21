"""按改动范围选择现有测试。命令只检查，不自动格式化、打包或发布。"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from .project import OPENAPI, ROOT, available, scratch


def python_tests(paths: set[str]) -> list[str]:
    targets = {
        p
        for p in paths
        if p.startswith("tests/test_") and p.endswith(".py") and available(p)
    }
    if any(p.endswith(".md") for p in paths):
        targets.add("tests/test_documentation.py")
    if any(
        p.startswith(("tools/check", ".codex/hooks.json", "tests/test_project_checks"))
        for p in paths
    ):
        targets.update({"tests/test_project_checks.py", "tests/test_architecture.py"})
    for p in paths:
        if not p.startswith("backend/"):
            continue
        targets.add("tests/test_architecture.py")
        if "/api/" in p or "/models/" in p:
            targets.add("tests/test_api_routes_contracts.py")
        for topic in (
            "render",
            "pipeline",
            "tasks",
            "convert",
            "history",
            "recognize",
            "ai",
            "syntax",
            "jianpu",
            "settings",
            "correct",
            "export",
            "files",
        ):
            if f"/{topic}/" in p or Path(p).stem.startswith(topic):
                targets.update(
                    f"tests/{t.name}"
                    for t in (ROOT / "tests").glob(f"test_{topic}*.py")
                )
    if not targets and any(p.endswith(".py") for p in paths):
        targets.add("tests/test_architecture.py")
    return sorted(targets)


def commands(
    paths: set[str], full: bool, tmp: Path
) -> Iterator[tuple[Path, list[str]]]:
    py = [sys.executable, "-B", "-m"]
    changed = sorted(p for p in paths if p.endswith(".py") and available(p))
    lint = (
        [
            "backend",
            "tests",
            "tools",
            "build-app.py",
            "pyinstaller_entry.py",
            "scripts/export_openapi.py",
        ]
        if full
        else changed
    )
    if lint:
        yield ROOT, [*py, "ruff", "check", "--", *lint]
        yield ROOT, [*py, "ruff", "format", "--check", "--", *lint]
    tests = python_tests(paths)
    if full or tests:
        yield (
            ROOT,
            [
                *py,
                "pytest",
                "-q",
                "--tb=short",
                "-p",
                "no:cacheprovider",
                f"--basetemp={tmp / 'pytest'}",
                *(["tests"] if full else tests),
            ],
        )

    desktop = ROOT / "desktop"
    pnpm = shutil.which("pnpm") or "pnpm"
    user_interface = any(p.startswith("desktop/") for p in paths)
    if full or user_interface:
        yield desktop, [pnpm, "lint"]
        yield desktop, [pnpm, "typecheck"]
        yield desktop, [pnpm, "test:utils"]
    elif any(p.startswith("tools/check") for p in paths):
        yield desktop, ["node", "--test", "scripts/test-architecture.mjs"]
    if (
        full
        or OPENAPI in paths
        or any(
            p.startswith(
                (
                    "backend/score_trans/api/",
                    "backend/score_trans/models/",
                    "scripts/export_openapi.py",
                    "desktop/scripts/export-openapi.mjs",
                )
            )
            for p in paths
        )
    ):
        yield desktop, [pnpm, "check:api-types"]


def details(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) <= 24:
        return "\n".join(lines)
    errors = [
        line
        for line in lines
        if any(
            s in line
            for s in ("error TS", "FAILED", "ERROR", "not ok", "AssertionError", "✖")
        )
    ]
    return "\n".join(errors[:12] + lines[:5] + ["…"] + lines[-7:])


def validate(paths: set[str], full: bool) -> list[dict]:
    results = []
    with TemporaryDirectory(prefix="standards-", dir=scratch("tests")) as directory:
        tmp = Path(directory)
        env = dict(
            os.environ,
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUTF8="1",
            PYTHONPATH=str(ROOT / "backend"),
            SCORE_TRANS_API_AUTH_DISABLED="1",
            SCORE_TRANS_DATA_DIR=str(tmp / "data"),
            SCORE_TRANS_CACHE_DIR=str(tmp / "cache"),
            SCORE_TRANS_WORKDIR=str(tmp / "work"),
            TMPDIR=directory,
            TEMP=directory,
            TMP=directory,
        )
        for cwd, args in commands(paths, full, tmp):
            proc = subprocess.run(
                args,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=600 if full else 120,
            )
            log = proc.stdout.decode("utf8", "replace")
            label = " ".join([Path(args[0]).name, *args[1:5]])
            if not proc.returncode:
                passed = [
                    line.strip()
                    for line in log.splitlines()
                    if " passed" in line or line.startswith(("# pass ", "ℹ pass "))
                ]
                if passed:
                    label += "  " + passed[-1][:100]
            results.append(
                {
                    "command": label,
                    "ok": proc.returncode == 0,
                    "output": details(log) if proc.returncode else "",
                }
            )
            if proc.returncode and not full:
                break
    return results
