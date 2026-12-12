"""Git 范围与源码读取。文件列表使用 NUL 分隔，新增和已暂存的文件都要检查。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "tools/checks/baseline.json"
OPENAPI = "desktop/src/renderer/src/models/openapi.ts"
SOURCES = ("backend/score_trans/", "desktop/src/")
EXTRA = {
    "pyproject.toml",
    "uv.lock",
    ".codex/hooks.json",
    ".gitignore",
    "desktop/pnpm-lock.yaml",
}


def git(*args: str, data: bytes | None = None) -> bytes:
    command = ["git", "--no-optional-locks", *args]
    return subprocess.run(
        command, cwd=ROOT, input=data, capture_output=True, check=True
    ).stdout


def revision(ref: str = "HEAD") -> str:
    return (
        git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .decode()
        .strip()
    )


def paths(*args: str) -> set[str]:
    return {os.fsdecode(x) for x in git(*args).split(b"\0") if x}


def relevant(path: str) -> bool:
    if path.startswith(
        ("third_party/", "website/", "desktop/build/", "desktop/licenses/")
    ):
        return False
    if path in EXTRA or path == BASELINE:
        return True
    suffix = Path(path).suffix
    if suffix in {".py", ".ts", ".tsx", ".vue", ".js", ".css", ".mjs", ".cjs", ".md"}:
        return True
    return path.startswith(("backend/", "desktop/", "tests/", "tools/")) and suffix in {
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".html",
    }


def project_files() -> set[str]:
    names = paths("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    # 根目录开发约定在部分工作树只保留本地副本。
    if (ROOT / "AGENTS.md").is_file():
        names.add("AGENTS.md")
    return {p for p in names if relevant(p)}


def changes(base: str) -> set[str]:
    tracked = paths("diff", "--no-renames", "--name-only", "-z", base, "--")
    new = paths("ls-files", "--others", "--exclude-standard", "-z")
    return {p for p in tracked | new if relevant(p)}


def source(path: str) -> bool:
    if path == OPENAPI:
        return False
    return (path.startswith(SOURCES[0]) and path.endswith(".py")) or (
        path.startswith(SOURCES[1])
        and path.endswith((".ts", ".tsx", ".vue", ".js", ".mjs", ".cjs"))
    )


def available(path: str) -> bool:
    file = ROOT / path
    return (
        file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(ROOT)
    )


def fingerprints() -> dict[str, str]:
    """只保存摘要，不保存用户提示、谱面或源码副本。"""
    return {
        p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        for p in sorted(project_files())
        if available(p)
    }


def blobs(base: str, names: set[str]) -> dict[str, str]:
    """一次读取对照提交。缺失文件表示本次新增，不享受历史例外。"""
    if not names:
        return {}
    order = sorted(names)
    data = b"".join(os.fsencode(f"{base}:{p}") + b"\0" for p in order)
    result = git("cat-file", "--batch", "-Z", data=data)
    index = 0
    files = {}
    for name in order:
        end = result.index(b"\0", index)
        header = result[index:end]
        index = end + 1
        if header.endswith(b" missing"):
            continue
        _, kind, size = header.split()
        if kind != b"blob":
            raise ValueError(f"无法读取 {name}")
        end = index + int(size)
        files[name] = result[index:end].decode("utf-8-sig")
        index = end + 1
    return files


def scratch(kind: str) -> Path:
    root = (
        Path("D:/tmp/score_trans")
        if os.name == "nt" and Path("D:/").exists()
        else (Path(tempfile.gettempdir()) / "score_trans")
    )
    folder = root / kind
    folder.mkdir(parents=True, exist_ok=True)
    return folder
