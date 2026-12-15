"""Local engine destinations are independent of signed release metadata."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from .packages import inventory


def load_roots(default: Path) -> dict[str, Path]:
    file = default / "directories.json"
    if not file.exists():
        return {}
    values = json.loads(file.read_text(encoding="utf8"))
    return {key: Path(path) for key, path in values.items()}


def save_roots(default: Path, roots: dict[str, Path]) -> None:
    default.mkdir(parents=True, exist_ok=True)
    tmp = default / "directories.tmp"
    tmp.write_text(json.dumps({k: str(v) for k, v in roots.items()}), encoding="utf8")
    tmp.replace(default / "directories.json")


def select_root(path: str | None, default: Path, roots: dict[str, Path]) -> Path:
    if path is None or (path and not Path(path).is_absolute()):
        raise ValueError("请选择有效的绝对路径")
    default.mkdir(parents=True, exist_ok=True)
    if not path:
        return default
    base = Path(path).resolve(strict=True)
    if not base.is_dir():
        raise ValueError("请选择文件夹")
    if base == default.resolve():
        return default
    target = (
        base if base.name == "ScoreTrans-components" else base / "ScoreTrans-components"
    )
    if target.resolve() != target:
        raise ValueError("组件目录不能是链接")
    for root in (default.resolve(), *roots.values()):
        if target != root and (
            target.is_relative_to(root) or root.is_relative_to(target)
        ):
            raise ValueError("请勿嵌套引擎目录")
    target.mkdir(exist_ok=True)
    marker = target / ".score-trans"
    if not marker.is_file():
        if any(target.iterdir()):
            raise ValueError("目标组件目录已被占用，请选择其他目录")
        marker.touch(exist_ok=False)
    with TemporaryDirectory(dir=target):
        pass
    return target


def copy_components(parts: dict[str, Path], target: Path, cancel: Event) -> None:
    def check(_: int) -> None:
        if cancel.is_set():
            raise InterruptedError("已取消切换目录")

    for source in set(parts.values()):
        check(0)
        dest = target / source.name
        files = inventory(source, check)
        if not files or source.is_symlink() or source.is_junction():
            raise ValueError("原组件缺失，请先修复引擎")
        if dest.exists():
            if (
                dest.is_symlink()
                or dest.is_junction()
                or inventory(dest, check) != files
            ):
                raise ValueError("目标目录存在不一致的组件，请先修复或选择其他目录")
            continue
        with TemporaryDirectory(dir=target) as temp:
            staged = Path(temp) / "component"
            shutil.copytree(source, staged)
            if inventory(staged, check) != files:
                raise ValueError("复制组件校验失败")
            staged.rename(dest)
