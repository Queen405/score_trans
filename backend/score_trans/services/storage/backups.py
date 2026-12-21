"""Self-contained snapshots. Only immutable backup copies share disk blocks."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ...dao.snapshot import DATABASES, snapshot_databases
from ...dao.upgrade import count_history, inspect_work

BACKUP_ID = re.compile(r"[0-9]{14}-[a-f0-9]{32}")


def safe(path: Path) -> Path:
    if (
        not path.is_absolute()
        or path.is_symlink()
        or path.is_junction()
        or path.resolve() != path
    ):
        raise ValueError(f"Linked or invalid storage path: {path}")
    return path


def write_json(path: Path, value: dict) -> None:
    temp = path.with_name(uuid4().hex)
    with temp.open("x", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def digest(path: Path) -> str:
    with safe(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def originals(root: Path) -> list[Path]:
    result = []
    if safe(root).is_dir():
        for folder in root.iterdir():
            if folder.name.startswith(".writing-") or not safe(folder).is_dir():
                continue
            for item in folder.iterdir():
                if not safe(item).is_file():
                    raise ValueError(f"Invalid original: {item.name}")
                result.append(item)
    return result


def copy_originals(source: Path, target: Path, previous: Path | None = None) -> None:
    safe(target).mkdir(parents=True, exist_ok=True)
    for item in originals(source):
        key = item.relative_to(source)
        dest = target / key
        dest.parent.mkdir(exist_ok=True)
        checksum = digest(item)
        if (
            previous
            and (previous / key).is_file()
            and digest(previous / key) == checksum
        ):
            try:
                os.link(previous / key, dest)
            except OSError:
                shutil.copy2(item, dest)
        else:
            shutil.copy2(item, dest)
        if digest(dest) != checksum:
            raise OSError(f"Copy failed: {key}")


def inventory(root: Path) -> dict[str, str]:
    files = [
        *safe(root / "work").iterdir(),
        *originals(root / "originals"),
        root / "storage-paths.json",
    ]
    return {p.relative_to(root).as_posix(): digest(p) for p in files}


def snapshots(data: Path) -> list[Path]:
    folder = safe(data / "backups")
    if not folder.exists():
        return []
    return sorted(
        (
            safe(p)
            for p in folder.iterdir()
            if BACKUP_ID.fullmatch(p.name) and (p / "manifest.json").is_file()
        ),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )


def validated(data: Path, key: str) -> Path:
    if not BACKUP_ID.fullmatch(key):
        raise ValueError("Invalid backup ID")
    root = safe(data / "backups" / key)
    info = json.loads(safe(root / "manifest.json").read_bytes())
    if (
        not (root / "work/history.db").is_file()
        or not safe(root / "originals").is_dir()
    ):
        raise ValueError("备份不完整 / Incomplete backup")
    if info["checksums"] != inventory(root) or info["id"] != key:
        raise ValueError("备份校验失败 / Backup checksum mismatch")
    return root


def create_backup(
    config: dict, version: str, kind: str, source: Path | None = None
) -> Path:
    data = Path(config["dataDir"])
    base = safe(data / "backups")
    base.mkdir(mode=0o700, exist_ok=True)
    previous = snapshots(data)
    now = datetime.now(timezone.utc)
    key = now.strftime("%Y%m%d%H%M%S-") + uuid4().hex
    with TemporaryDirectory(dir=base) as scratch:
        root = Path(scratch) / key
        work = root / "work"
        work.mkdir(parents=True)
        snapshot_databases(safe(data / "work"), work)
        files = source or data / "originals"
        if not (work / "history.db").is_file() or not safe(files).is_dir():
            raise ValueError("缺少历史库或原谱目录 / Missing history or originals")
        copy_originals(
            files, root / "originals", previous[0] / "originals" if previous else None
        )
        write_json(root / "storage-paths.json", config)
        info = {
            "id": key,
            "created": now.isoformat(),
            "version": version,
            "kind": kind,
            "count": count_history(work),
            "schemas": inspect_work(work),
            "checksums": inventory(root),
        }
        info["bytes"] = sum((root / name).stat().st_size for name in info["checksums"])
        write_json(root / "manifest.json", info)
        root.rename(base / key)
    return validated(data, key)


def _remove_snapshot(folder: Path, info: dict) -> None:
    # Never recursively delete a backup folder. Extra files belong to the user.
    files = {folder / name for name in info["checksums"]}
    files.add(folder / "manifest.json")
    directories = {folder / "work", folder / "originals"}
    directories.update(item.parent for item in files if item.parent != folder)
    if set(folder.rglob("*")) != files | directories:
        return
    if any(item.name not in DATABASES for item in (folder / "work").iterdir()):
        return
    for item in files:
        safe(item).unlink()
    for directory in sorted(
        directories, key=lambda path: len(path.parts), reverse=True
    ):
        directory.rmdir()
    folder.rmdir()


def prune(data: Path, keep: int) -> None:
    # A damaged copy must not displace a good backup or fail a completed upgrade.
    retained = 0
    for folder in snapshots(data):
        try:
            info = json.loads(safe(folder / "manifest.json").read_bytes())
            if not isinstance(info, dict) or info.get("kind") != "upgrade":
                continue
            validated(data, folder.name)
            retained += 1
            if retained > max(1, keep):
                _remove_snapshot(folder, info)
        except (OSError, ValueError, KeyError, TypeError):
            logging.getLogger(__name__).warning(
                "Skipped backup cleanup: %s", folder.name
            )
