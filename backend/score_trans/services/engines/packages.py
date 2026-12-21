"""Verify a signed release before accepting any archive or executable."""

from __future__ import annotations
from collections.abc import Callable
import hashlib
import os
import shutil
import stat
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from ...models.engines import Catalog, Component
from ...config.paths import USER_DATA_ROOT

BASE = os.getenv(
    "SCORE_TRANS_ENGINE_URL",
    "https://score-trans-1320022301.cos.ap-beijing.myqcloud.com/engines",
).rstrip("/")
KEY = os.getenv("SCORE_TRANS_ENGINE_PUBLIC_KEY", "")
ROOT = USER_DATA_ROOT.parent if USER_DATA_ROOT.name == "data" else USER_DATA_ROOT
ROOT = Path(os.getenv("SCORE_TRANS_ENGINE_ROOT") or ROOT)
ENGINE_DIR = ROOT / "engines"
DOWNLOADS = ROOT / "downloads" / "engines"
Notify = Callable[[int], None]


def catalog() -> Catalog:
    if not KEY:
        raise ValueError("未配置引擎发布公钥")
    r = httpx.get(BASE + "/manifest.json", timeout=15)
    r.raise_for_status()
    return verify(r.content, KEY)


def verify(raw: bytes, key: str) -> Catalog:
    import json

    envelope = json.loads(raw)
    data = envelope["payload"].encode("utf8")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(envelope["signature"]), data
        )
    except InvalidSignature as exc:
        raise ValueError("引擎清单签名无效") from exc
    return Catalog.model_validate_json(data)


def download(c: Component, notify: Notify, downloads: Path | None = None) -> Path:
    downloads = downloads or DOWNLOADS
    downloads.mkdir(parents=True, exist_ok=True)
    path = downloads / (c.sha256 + ".part")
    size = path.stat().st_size if path.exists() else 0
    if size < c.size:
        headers = {"Range": f"bytes={size}-"} if size else {}
        with httpx.stream(
            "GET", BASE + "/" + c.sha256 + ".zip", headers=headers, timeout=40
        ) as response:
            response.raise_for_status()
            if response.status_code != 206:
                size = 0
            with path.open("ab" if size else "wb") as stream:
                for chunk in response.iter_bytes(256 * 1024):
                    size += len(chunk)
                    if size > c.size:
                        raise ValueError("引擎包过大")
                    stream.write(chunk)
                    notify(size)
    with path.open("rb") as stream:
        valid = (
            size == c.size
            and hashlib.file_digest(stream, "sha256").hexdigest() == c.sha256
        )
    if not valid:
        path.unlink()
        raise ValueError("引擎包校验失败")
    return path


def extract(path: Path, target: Path, limit: int, notify: Notify) -> None:
    with zipfile.ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) != limit:
            raise ValueError("解压大小不符")
        for info in z.infolist():
            name = info.filename
            if (
                ":" in name
                or chr(92) in name
                or name.startswith("/")
                or ".." in name.split("/")
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise ValueError("引擎包路径无效")
            dest = target / name
            if not dest.resolve().is_relative_to(target.resolve()):
                raise ValueError("路径越界")
            if info.is_dir():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if info.external_attr >> 16 & 0o111:
                dest.chmod(0o755)
            notify(0)


def inventory(root: Path, notify: Notify) -> dict[str, str]:
    files = {}
    for p in root.rglob("*"):
        if p.is_file() and p != root / ".inventory":
            with p.open("rb") as stream:
                files[p.relative_to(root).as_posix()] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
            notify(0)
    return files


def reusable(dest: Path, notify: Notify) -> bool:
    import json

    try:
        recorded = json.loads((dest / ".inventory").read_text(encoding="utf8"))
        return bool(recorded) and recorded == inventory(dest, notify)
    except InterruptedError:
        raise
    except (OSError, ValueError):
        return False


def install_component(c: Component, notify: Notify, root: Path | None = None) -> Path:
    import json

    root = root or ENGINE_DIR
    dest = root / c.sha256
    if reusable(dest, notify):
        return dest
    root.mkdir(parents=True, exist_ok=True)
    path = download(c, notify, root / "downloads" if root != ENGINE_DIR else None)
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "content"
        extract(path, stage, c.expanded, notify)
        (stage / ".inventory").write_text(
            json.dumps(inventory(stage, notify)), encoding="utf8"
        )
        backup = Path(tmp) / "old"
        if dest.exists():
            dest.rename(backup)
        try:
            stage.rename(dest)
        except OSError:
            if backup.exists():
                backup.rename(dest)
            raise
    path.unlink()
    return dest
