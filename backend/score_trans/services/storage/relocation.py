"""仅在重启时执行用户请求的目录切换。后端尚未接受上传、识别和历史写入。"""

from __future__ import annotations

import hashlib
import json
import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from .backups import copy_originals, create_backup
from ...dao.upgrade import library_lock
from ...dao.history.restore import prepare_history
from ...dao.snapshot import snapshot_databases, validate_companions


def _copy_checked(item: Path, destination: Path) -> None:
    if not item.is_file() or item.is_symlink():
        raise ValueError(f"上传文件类型无效 {item.name}")
    copied = shutil.copy2(item, destination / item.name)
    with item.open("rb") as src, copied.open("rb") as dst:
        if (
            hashlib.file_digest(src, "sha256").digest()
            != hashlib.file_digest(dst, "sha256").digest()
        ):
            raise OSError(f"上传文件复制不完整 {item.name}")


def _copy_flat_files(source: Path, target: Path) -> None:
    index = source / "index.json"
    if not index.is_file() or index.is_symlink():
        return
    for key, value in json.loads(index.read_text(encoding="utf8")).items():
        if not key or key in (".", "..") or Path(key).name != key:
            raise ValueError("无效的文件编号")
        path = Path(value)
        if path.parent == source and path.is_file() and not (target / key).exists():
            (target / key).mkdir()
            _copy_checked(path, target / key)


def _copy_uploads(source: Path, target: Path) -> None:
    """文件 ID 即目录名。索引中的绝对路径随本次目标目录重建。"""
    if not source.is_dir():
        return
    for folder in source.iterdir():
        # 只复制已注册的文件。中断写入留下的暂存目录不属于用户的谱面。
        if folder.name.startswith(".writing-") or not folder.is_dir():
            continue
        if folder.is_symlink() or folder.resolve().parent != source:
            raise ValueError(f"上传目录包含链接 {folder.name}")
        destination = target / folder.name
        destination.mkdir()
        for item in folder.iterdir():
            _copy_checked(item, destination)
    _copy_flat_files(source, target)


def _stage(stack: ExitStack, target: Path) -> Path:
    """暂存目录与目标同卷。目标非空时不合并，避免覆盖另一份工作区。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or (target.exists() and any(target.iterdir())):
        raise FileExistsError(f"目标目录已有数据 {target}")
    scratch = stack.enter_context(
        TemporaryDirectory(dir=target.parent, prefix=".score-trans-")
    )
    content = Path(scratch) / target.name
    content.mkdir()
    return content


def _content(root: str, child: str) -> Path:
    base = Path(root)
    path = base / child
    if (
        not base.is_absolute()
        or base.is_symlink()
        or base.is_junction()
        or path.is_symlink()
        or path.is_junction()
    ):
        raise ValueError(f"无效存储路径 / Invalid storage path: {path}")
    return path.resolve()


def _check_existing(directory: Path) -> None:
    if not directory.is_dir():
        raise ValueError(f"原目录不存在 / Missing directory: {directory}")
    with TemporaryDirectory(dir=directory):
        pass


def _validate_pairs(pairs: list[tuple[Path, Path]]) -> None:
    locations = {path for pair in pairs for path in pair}
    if any(a in b.parents for a in locations for b in locations) or set(pairs[0]) & set(
        pairs[1]
    ):
        raise ValueError("数据和上传目录不能相互嵌套")
    for work in pairs[0]:
        for uploads in pairs[1]:
            if work.parent.is_relative_to(
                uploads.parent
            ) or uploads.parent.is_relative_to(work):
                raise ValueError("数据和缓存目录不能相互嵌套")


def _prepare(stack: ExitStack, request: dict, pending: dict) -> list[tuple[Path, Path]]:
    pairs = [
        (_content(request[key], child), _content(pending[key], child))
        for key, child in (("dataDir", "work"), ("cacheDir", "uploads"))
    ]
    _validate_pairs(pairs)
    staged = []
    for (source, target), copy, mode in zip(
        pairs, (snapshot_databases, _copy_uploads), ("useData", "useCache"), strict=True
    ):
        if source == target:
            continue
        if pending.get(mode) is True:
            _check_existing(target)
            continue
        if mode == "useData" and not source.is_dir():
            raise FileNotFoundError(f"原数据目录不存在 / Missing source: {source}")
        output = _stage(stack, target)
        if mode == "useData" and (source.parent / "originals").is_dir():
            originals = target.parent / "originals"
            temp = _stage(stack, originals)
            copy_originals(source.parent / "originals", temp)
            staged.append((temp, originals))
        if mode != "useCache" or not (pairs[0][0].parent / "originals").is_dir():
            copy(source, output)
        staged.append((output, target))
    if pending.get("useData") is True and pairs[0][0] != pairs[0][1]:
        stack.enter_context(library_lock(pairs[0][1].parent))
        validate_companions(pairs[0][1])
        history = pairs[0][1] / "history.db"
        if not history.is_file():
            raise FileNotFoundError(history)
        # Versioned desktop startup snapshots the library together with legacy
        # uploads in protect() before upgrading the staged database.
        if not request.get("configVersion"):
            prepare_history(history)
    return staged


def apply_change(config_path: Path) -> None:
    """两份快照都验证成功后才切换配置。异常只撤回当前调用发布的目录。"""
    original = config_path.read_bytes()
    request = json.loads(original)
    pending = request["pending"]
    with ExitStack() as stack:
        staged = _prepare(stack, request, pending)
        locations = {key: pending[key] for key in ("dataDir", "cacheDir")}
        if request.get("configVersion"):
            locations["historyExpected"] = True
        if "keep" in request:
            locations["keep"] = request["keep"]
        # Shared or adopted uploads may still belong to another history library.
        if pending.get("useCache") or (
            pending["cacheDir"] == request["cacheDir"]
            and (
                request.get("protectUploads")
                or pending["dataDir"] != request["dataDir"]
            )
        ):
            locations["protectUploads"] = True
        scratch = stack.enter_context(TemporaryDirectory(dir=config_path.parent))
        config = Path(scratch) / config_path.name
        config.write_text(json.dumps(locations, ensure_ascii=False), encoding="utf-8")
        if config_path.read_bytes() != original:
            raise RuntimeError("存储设置已更改")
        published: list[tuple[Path, Path]] = []
        try:
            for output, target in staged:
                if target.exists():
                    target.rmdir()  # 只接受空目录
                output.rename(target)
                published.append((output, target))
            config.replace(config_path)
        except Exception:
            for output, target in reversed(published):
                target.rename(output)
            raise


def switch_library(file: Path, current: dict, version: str) -> None:
    with library_lock(Path(current["dataDir"])):
        create_backup(current, version, "before-switch")
        apply_change(file)
