"""Offline desktop upgrade. No API requests are accepted while swapping stores."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from uuid import uuid4

from ...dao.snapshot import DATABASES, snapshot_databases
from ...dao.upgrade import DatabaseError, inspect_work, library_lock, upgrade_work
from ...dao.history.history_dao import HistoryDao
from ...dao.history.schema import SCHEMA_VERSION
from .backups import copy_originals, create_backup, prune, safe, validated, write_json
from .relocation import _copy_uploads

STATE = ".score-trans.json"
JOURNAL = ".upgrade.json"
STORES = [
    "work/" + name + suffix
    for name in DATABASES
    for suffix in ("", "-wal", "-shm", "-journal")
]
ITEMS = [*STORES, "originals", STATE]


def recover(data: Path) -> None:
    journal = safe(data / JOURNAL)
    if not journal.exists():
        return
    token = json.loads(journal.read_bytes())["transaction"]
    if len(token) != 32 or not token.isalnum():
        raise ValueError("Invalid recovery journal")
    stage = safe(data / (".upgrade-" + token))
    if not stage.is_dir():
        raise ValueError("Missing recovery files")
    for key in reversed(ITEMS):
        old, current = safe(stage / "old" / key), safe(data / key)
        if old.exists():
            if current.exists():
                current.rename(stage / ("rejected-" + current.name))
            old.rename(current)
        elif (stage / ("new-" + current.name)).exists() and current.exists():
            current.rename(stage / ("rejected-" + current.name))
    journal.unlink()


def _publish(data: Path, stage: Path) -> None:
    (stage / "old/work").mkdir(parents=True)
    (data / "work").mkdir(exist_ok=True)
    write_json(data / JOURNAL, {"transaction": stage.name.removeprefix(".upgrade-")})
    try:
        for key in ITEMS:
            source, dest = stage / "next" / key, safe(data / key)
            if not source.exists() and not (
                key in STORES and (stage / "next/work").exists()
            ):
                continue
            if dest.exists():
                dest.rename(stage / "old" / key)
            else:
                (stage / ("new-" + dest.name)).touch()
            if source.exists():
                source.rename(dest)
        inspect_work(data / "work")
        (data / JOURNAL).unlink()
    except Exception:
        recover(data)
        raise


def _prepare_files(config: dict, target: Path) -> Path:
    data, cache = Path(config["dataDir"]), Path(config["cacheDir"])
    if safe(data / "originals").is_dir():
        return data / "originals"
    source = safe(cache / "uploads")
    target.mkdir()
    if source.is_dir():
        _copy_uploads(source, target)
    return target


def _check_state(data: Path, config: dict, version: str) -> dict:
    path = safe(data / STATE)
    state = json.loads(path.read_bytes()) if path.exists() else {}
    if state and tuple(map(int, state["version"].split("."))) > tuple(
        map(int, version.split("."))
    ):
        raise ValueError("请使用较新的软件打开 / Newer application required")
    if state and not safe(data / "originals").is_dir():
        raise FileNotFoundError(data / "originals")
    versions = inspect_work(safe(data / "work"))
    expected = set(state.get("databases", []))
    if config.get("historyExpected"):
        expected.add("history.db")
    if missing := expected.difference(versions):
        raise FileNotFoundError(f"数据库缺失 / Missing databases: {sorted(missing)}")
    if not state and not versions and (data / "backups").exists():
        raise ValueError("已有备份，请恢复数据 / Existing backups found")
    if versions and "history.db" not in versions:
        raise FileNotFoundError(data / "work/history.db")
    if versions.get("history.db") != SCHEMA_VERSION:
        state.pop("version", None)
    return state


def _space(data: Path, cache: Path, restore: str) -> None:
    work = data / "work"
    database_bytes = sum(p.stat().st_size for p in work.glob("*.db*") if p.is_file())
    files = data / "originals"
    copies = 1
    if not files.exists():
        files = cache / "uploads"
        copies = 2
    required = database_bytes * 2 + copies * sum(
        p.stat().st_size for p in files.glob("*/*") if p.is_file()
    )
    if restore:
        required += sum(
            p.stat().st_size for p in validated(data, restore).rglob("*") if p.is_file()
        )
    if shutil.disk_usage(data).free < required:
        raise OSError(f"磁盘空间不足 / Need at least {required} bytes")


def _build(config: dict, version: str, state: dict, target: Path, restore: str) -> None:
    data = Path(config["dataDir"])
    versions = {} if state.get("rescue") else inspect_work(data / "work")
    source = (
        data / "originals"
        if state.get("rescue")
        else _prepare_files(config, target / "originals")
    )
    snapshot = None
    if versions:
        snapshot = create_backup(
            config,
            state.get("version", "legacy"),
            "before-restore" if restore else "upgrade",
            source,
        )
    if restore:
        snapshot = validated(data, restore)
        if source.parent == target:
            shutil.rmtree(source)
        copy_originals(snapshot / "originals", target / "originals")
    work = target / "work"
    work.mkdir()
    if snapshot:
        snapshot_databases(snapshot / "work", work)
    upgrade_work(work)
    versions = inspect_work(work)
    write_json(target / STATE, {"version": version, "databases": list(versions)})


def protect(config: dict, version: str, restore: str = "") -> int:
    data = safe(Path(config["dataDir"]))
    cache = safe(Path(config["cacheDir"]))
    if not cache.is_dir():
        raise FileNotFoundError(cache)
    with library_lock(data):
        recover(data)
        if restore:
            validated(data, restore)
        try:
            state = _check_state(data, config, version)
        except (DatabaseError, FileNotFoundError, ValueError) as error:
            if (
                not restore
                or "Newer application" in str(error)
                or "Unsupported database version" in str(error)
            ):
                raise
            # Preserve damaged files even when SQLite cannot make a snapshot.
            state = {"rescue": True}
        if state.get("version") == version and not restore:
            return 0
        _space(data, cache, restore)
        stage = data / (".upgrade-" + uuid4().hex)
        target = stage / "next"
        target.mkdir(parents=True)
        try:
            _build(config, version, state, target, restore)
            _publish(data, stage)
            if state.get("rescue"):
                stage.rename(data / (".recovered-" + uuid4().hex))
        finally:
            if (
                stage.exists()
                and not state.get("rescue")
                and not (data / JOURNAL).exists()
            ):
                shutil.rmtree(stage)
        prune(data, int(config.get("keep", 5)))
        if not (data / "work/history.db").exists():
            return 0
        ids = HistoryDao(data / "work/history.db").referenced_file_ids()
        return sum(not (data / "originals" / key).is_dir() for key in ids)
