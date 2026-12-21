"""Build immutable on-demand components from a staged platform directory."""

from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def archive(root: Path, out: Path) -> dict:
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
    if not files:
        raise ValueError(f"Empty component: {root}")
    tmp = out / (root.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for p in files:
            if p.is_symlink():
                raise ValueError(p)
            z.write(p, p.relative_to(root))
    with tmp.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    size = tmp.stat().st_size
    tmp.replace(out / (digest + ".zip"))
    return dict(size=size, expanded=sum(p.stat().st_size for p in files), sha256=digest)


def publish(stage: Path, out: Path, key: Ed25519PrivateKey) -> None:
    out.mkdir(parents=True, exist_ok=True)
    catalog = json.loads((stage / "components.json").read_text(encoding="utf8"))
    cache = {}
    for platform in catalog["platforms"].values():
        for release in platform.values():
            for role, name in release["components"].items():
                if name not in cache:
                    cache[name] = archive(stage / name, out)
                release["components"][role] = cache[name]
    payload = json.dumps(catalog, sort_keys=True, separators=(",", ":"))
    envelope = dict(payload=payload, signature=key.sign(payload.encode()).hex())
    (out / "manifest.json").write_text(json.dumps(envelope), encoding="utf8")
    print("Public key:", key.public_key().public_bytes_raw().hex())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ["stage", "out", "key"]:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    publish(
        args.stage,
        args.out,
        Ed25519PrivateKey.from_private_bytes(args.key.read_bytes()),
    )
