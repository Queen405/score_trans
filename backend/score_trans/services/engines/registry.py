from __future__ import annotations
from contextlib import contextmanager
import json
import platform
import shutil
import sys
import threading
from pathlib import Path
from typing import Iterator
from ...models.engines import Release, Engine, Engines
from ...utils.installation import java_binary_name
from .java_paths import launcher_directory
from .locations import load_roots, select_root, copy_components, save_roots
from .packages import ENGINE_DIR, catalog, install_component
from ..recognize.copista import worker, command, Worker
from tempfile import TemporaryDirectory
import subprocess

PLATFORM = {"win32": "windows-x64", "darwin": "macos-arm64"}.get(
    sys.platform, platform.system()
)
LOCK = threading.RLock()
ACTIVE = ENGINE_DIR / "installed.json"
DEFAULT = ENGINE_DIR / "default.txt"


def default_engine() -> Engine:
    return (
        Engines(default=DEFAULT.read_text().strip()).default
        if DEFAULT.exists()
        else "audiveris"
    )


USERS: dict[str, int] = {}
STATE = Engines(gpu=bool(shutil.which("nvidia-smi")))
CANCEL = threading.Event()


def installed() -> dict[str, Release]:
    if not ACTIVE.exists():
        return {}
    return {
        k: Release.model_validate(v)
        for k, v in json.loads(ACTIVE.read_text(encoding="utf8")).items()
    }


def directory(key: str) -> Path:
    return load_roots(ENGINE_DIR).get(key, ENGINE_DIR)


def parts(release: Release, key: str, root: Path | None = None) -> dict[str, Path]:
    base = root or directory(key)
    return {k: base / v.sha256 for k, v in release.components.items()}


def status() -> Engines:
    with LOCK:
        versions = {
            k: v.version
            for k, v in installed().items()
            if all(p.is_dir() for p in parts(v, k).values())
        }
        return STATE.model_copy(
            update={
                "directories": {k: str(v) for k, v in load_roots(ENGINE_DIR).items()},
                "default_directory": str(ENGINE_DIR),
                "installed": versions,
                "default": default_engine(),
            },
            deep=True,
        )


@contextmanager
def acquire(key: str) -> Iterator[Release | None]:
    with LOCK:
        if STATE.busy and (
            STATE.busy == key
            or (key.startswith("copista") and STATE.busy.startswith("copista"))
        ):
            raise ValueError("引擎管理任务进行中")
        release = installed().get(key)
        if release:
            USERS[key] = USERS.get(key, 0) + 1
    try:
        yield release
    finally:
        if release:
            with LOCK:
                USERS[key] -= 1


def activate(key: Engine, release: Release | None) -> None:
    with LOCK:
        if USERS.get(key):
            raise ValueError("引擎使用中，请稍后再试")
        old = installed()
        previous = old.pop(key, None)
        if release:
            old[key] = release
        if key.startswith("copista"):
            worker.close()
        ENGINE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = ACTIVE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({k: v.model_dump() for k, v in old.items()}), encoding="utf8"
        )
        tmp.replace(ACTIVE)
        used = {p for k, v in old.items() for p in parts(v, k).values()}
        if previous:
            for path in set(parts(previous, key).values()) - used:
                if path.is_dir():
                    shutil.rmtree(path)


def check_release(key: Engine, r: Release, root: Path | None = None) -> None:
    p = parts(r, key, root)
    if key == "audiveris":
        java = p["java"] / "bin" / java_binary_name()
        if not java.is_file() or not (p["core"] / "lib/audiveris.jar").is_file():
            raise ValueError("Audiveris 或 Java 缺失")
        with launcher_directory(p["java"]) as home:
            proc = subprocess.run(
                [str(home / "bin" / java_binary_name()), "-version"],
                capture_output=True,
                timeout=20,
                check=True,
            )
        if b'"25' not in proc.stderr:
            raise ValueError("Java 25 required")
        return
    if ("cuda" in p) != (key == "copista-cuda"):
        raise ValueError("推理设备不匹配")
    with TemporaryDirectory(dir=ENGINE_DIR) as temp:
        probe = Worker()
        try:
            probe.recognize(
                command(p), p["core"] / "probe.png", Path(temp), r.version, None
            )
        finally:
            probe.close()


def install(key: Engine, release: Release) -> None:
    root = directory(key)
    root.mkdir(parents=True, exist_ok=True)
    items = list(release.components.values())
    need = sum(c.size + c.expanded for c in items if not (root / c.sha256).exists())
    if shutil.disk_usage(root).free < need:
        raise ValueError("磁盘剩余空间不足")
    total = sum(c.size for c in items)
    done = 0

    def notify(size: int) -> None:
        if CANCEL.is_set():
            raise InterruptedError("已取消安装")
        STATE.progress = max(STATE.progress, min(99, (done + size) * 100 // total))

    for c in items:
        notify(0)
        install_component(c, notify, root)
        done += c.size
    notify(0)
    check_release(key, release)
    notify(0)
    activate(key, release)
    STATE.progress = 100


def change_directory(key: Engine, path: str | None) -> None:
    roots = load_roots(ENGINE_DIR)
    target = select_root(path, ENGINE_DIR, roots)
    source = directory(key)
    if source == target:
        return
    release = installed().get(key)
    if release:
        if key.startswith("copista"):
            worker.close()
        copy_components(parts(release, key), target, CANCEL)
        check_release(key, release, target)
    if CANCEL.is_set():
        raise InterruptedError("已取消切换目录")
    if target == ENGINE_DIR:
        roots.pop(key, None)
    else:
        roots[key] = target
    save_roots(ENGINE_DIR, roots)


def _in_use(key: Engine) -> bool:
    return any(
        count
        and (name == key or (name.startswith("copista") and key.startswith("copista")))
        for name, count in USERS.items()
    )


def _perform_action(key: Engine, action: str, path: str | None) -> None:
    if action == "directory":
        change_directory(key, path)
    elif action == "default":
        ENGINE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = DEFAULT.with_suffix(".tmp")
        tmp.write_text(key)
        tmp.replace(DEFAULT)
    elif action == "remove":
        activate(key, None)
    else:
        if action == "check" or not STATE.available:
            STATE.available = catalog().platforms[PLATFORM]
        if action == "install":
            if key.startswith("copista"):
                worker.close()
            install(key, STATE.available[key])


def manage(key: Engine, action: str, path: str | None = None) -> Engines:
    with LOCK:
        if action == "cancel":
            if STATE.busy == key:
                CANCEL.set()
            return status()
        if STATE.busy:
            raise ValueError("引擎管理任务进行中")
        if action in ("install", "remove", "directory") and _in_use(key):
            return status().model_copy(update={"error": "引擎使用中，请稍后再试"})
        STATE.busy = key
        STATE.progress = 0
        STATE.error = ""
        CANCEL.clear()
    try:
        _perform_action(key, action, path)
    except Exception as exc:
        STATE.error = str(exc) or type(exc).__name__
    finally:
        with LOCK:
            STATE.busy = None
            result = status()
    return result
