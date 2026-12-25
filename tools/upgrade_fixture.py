"""Exercise an actual previous release, then inspect the same profile after replacement."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"
RELEASE = "1.2.1"


def launch(executable: Path, profile: Path, phase: str) -> None:
    version = (
        (profile.parent / "previous/version").read_text()
        if phase == "seed"
        else json.loads((DESKTOP / "package.json").read_bytes())["version"]
    )
    subprocess.run(
        [
            "node",
            "scripts/smoke-upgrade.mjs",
            str(executable),
            str(profile),
            version,
            phase,
        ],
        cwd=DESKTOP,
        timeout=140,
        check=True,
    )


def populate(profile: Path) -> None:
    work = profile / "乐谱 Data/work"
    export = profile / "导出 Output"
    export.mkdir()
    (export / "score.txt").write_text("1 2 |")
    with closing(sqlite3.connect(work / "history.db")) as db, db:
        db.execute(
            "INSERT INTO history_batch (id,jianpu_text,page_count) VALUES(99,'1 2 |',1)"
        )
        db.execute(
            "INSERT INTO history_page (batch_id,input_file_id) VALUES(99,?)",
            ((profile / "file-id").read_text(),),
        )
    with closing(sqlite3.connect(work / "settings.db")) as db, db:
        db.executemany(
            "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
            [("output_dir", str(export)), ("test_provider_api_key", "test-only")],
        )
    with closing(sqlite3.connect(work / "ai_chat.db")) as db, db:
        db.execute("INSERT INTO ai_chat_session(id) VALUES('test')")
        db.execute(
            "INSERT INTO ai_chat_message(session_id,role,content) VALUES('test','user','sample')"
        )
    engines = profile / "engines"
    if not (engines / "installed.json").exists():
        engines.mkdir(exist_ok=True)
        installed = {}
        custom = profile / "引擎/ScoreTrans-components"
        for name in ["audiveris", "copista-cpu", "copista-cuda"]:
            key = hashlib.sha256(name.encode()).hexdigest()
            folder = (custom if name == "copista-cpu" else engines) / key
            folder.mkdir(parents=True)
            (folder / "marker").write_text(name)
            installed[name] = {
                "version": "test",
                "components": {"fixture": {"sha256": key, "size": 1, "expanded": 1}},
            }
        (engines / "installed.json").write_text(json.dumps(installed))
        (engines / "directories.json").write_text(
            json.dumps({"copista-cpu": str(custom)})
        )
        (engines / "default.txt").write_text("audiveris")
    (profile / "before.json").write_text(json.dumps(footprint(profile)))


def footprint(profile: Path) -> dict:
    checks = {}
    for name in ("engines", "引擎", "导出 Output"):
        for item in (profile / name).rglob("*"):
            if item.is_file():
                with item.open("rb") as stream:
                    checks[item.relative_to(profile).as_posix()] = hashlib.file_digest(
                        stream, "sha256"
                    ).hexdigest()
    return checks


def verify(profile: Path) -> None:
    if footprint(profile) != json.loads((profile / "before.json").read_bytes()):
        raise RuntimeError("Engine or export content changed")
    work = profile / "乐谱 Data/work"
    for dbname, query, expected in [
        ("history", "select jianpu_text from history_batch where id=99", "1 2 |"),
        (
            "settings",
            "select value from settings where key='output_dir'",
            str(profile / "导出 Output"),
        ),
        (
            "settings",
            "select value from settings where key='test_provider_api_key'",
            "test-only",
        ),
        (
            "ai_chat",
            "select content from ai_chat_message where session_id='test'",
            "sample",
        ),
    ]:
        with closing(
            sqlite3.connect((work / (dbname + ".db")).as_uri() + "?mode=ro", uri=True)
        ) as db:
            if db.execute(query).fetchone() != (expected,):
                raise RuntimeError("Changed data in " + dbname)


def seed(executable: Path, profile: Path) -> None:
    profile.mkdir(exist_ok=True)
    launch(executable, profile, "seed")
    populate(profile)


def check(executable: Path, profile: Path) -> None:
    for phase in ("verify", "restart"):
        launch(executable, profile, phase)
        verify(profile)


def verify_checksum(asset: Path, checksums: Path) -> None:
    """Accept GitHub's sanitized asset name when matching the release checksum."""
    with asset.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    normalized = asset.name.replace(" ", ".")
    expected = None
    for line in checksums.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if match and match[2].replace(" ", ".") == normalized:
            expected = match[1]
            break
    if expected != actual:
        raise RuntimeError("Previous installer checksum mismatch")


def previous(directory: Path, extension: str) -> Path:
    """Only run on disposable runners. Select the last published lower version."""
    repo = "Queen405/score_trans"
    tags = json.loads(
        subprocess.check_output(
            [
                "gh",
                "release",
                "list",
                "-R",
                repo,
                "--exclude-drafts",
                "--exclude-pre-releases",
                "--json",
                "tagName",
            ]
        )
    )
    current = json.loads((DESKTOP / "package.json").read_bytes())["version"]
    versions = [
        t["tagName"][1:] for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t["tagName"])
    ]

    def parts(version: str) -> tuple[int, ...]:
        return tuple(map(int, version.split(".")))

    old = max(
        (v for v in versions if parts(RELEASE) <= parts(v) < parts(current)), key=parts
    )
    directory.mkdir()
    subprocess.run(
        [
            "gh",
            "release",
            "download",
            "v" + old,
            "-R",
            repo,
            "-D",
            str(directory),
            "-p",
            "*." + extension,
            "-p",
            "SHA256SUMS.txt",
        ],
        check=True,
        timeout=360,
    )
    (asset,) = directory.glob("*." + extension)
    verify_checksum(asset, directory / "SHA256SUMS.txt")
    (directory / "version").write_text(old)
    return asset
