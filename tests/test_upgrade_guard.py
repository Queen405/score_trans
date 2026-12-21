from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from score_trans.dao.history.history_dao import HistoryDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.dao.tasks.task_dao import TaskDao
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.services.storage.guard import protect, library_lock
from score_trans.services.storage.backups import create_backup


def fixture(root: Path) -> dict:
    data = root / "乐谱 data"
    cache = root / "缓存"
    work = data / "work"
    HistoryDao(work / "history.db")
    SettingsDao(work / "settings.db")
    AiChatDao(work / "ai_chat.db")
    TaskDao(work / "tasks.db")
    with closing(sqlite3.connect(work / "history.db")) as db, db:
        db.execute("INSERT INTO history_batch(id,jianpu_text) VALUES(1,'1 2 |')")
        db.execute("INSERT INTO history_page(batch_id,input_file_id) VALUES(1,'f1')")
    source = cache / "uploads/f1/原谱.pdf"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"score")
    return {"dataDir": str(data), "cacheDir": str(cache)}


def test_upgrade_from_121(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    assert (data / "originals/f1/原谱.pdf").read_bytes() == b"score"
    assert (Path(config["cacheDir"]) / "uploads/f1/原谱.pdf").is_file()
    protect(config, "1.2.2")
    assert len(list(data.glob("backups/*/manifest.json"))) == 1


def test_restore_preserves_pre_restore_data(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    item = create_backup(config, "1.2.2", "manual")
    original = data / "originals/f1/原谱.pdf"
    original.write_bytes(b"changed")
    with closing(sqlite3.connect(data / "work/history.db")) as db, db:
        db.execute("UPDATE history_batch SET jianpu_text='modified'")
    protect(config, "1.2.2", item.name)
    assert original.read_bytes() == b"score"
    with closing(sqlite3.connect(data / "work/history.db")) as db:
        assert db.execute("select jianpu_text from history_batch").fetchone() == (
            "1 2 |",
        )
    assert any(
        p.read_bytes() == b"changed"
        for p in data.glob("backups/*/originals/f1/原谱.pdf")
    )


@pytest.mark.parametrize(
    "failure", ["missing", "future", "corrupt", "empty", "lock", "offline", "tampered"]
)
def test_protection_refuses_unsafe_start(tmp_path: Path, failure: str) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    dbfile = data / "work/history.db"
    restore = ""
    if failure == "missing":
        dbfile.unlink()
    elif failure == "future":
        with closing(sqlite3.connect(dbfile)) as db, db:
            db.execute("pragma user_version = 999")
    elif failure in ("empty", "corrupt"):
        dbfile.write_bytes(b"" if failure == "empty" else b"corrupt")
    elif failure == "lock":
        with library_lock(data), pytest.raises(sqlite3.OperationalError):
            protect(config, "1.2.3")
        return
    elif failure == "offline":
        config["cacheDir"] = str(tmp_path / "offline")
    else:
        backup = create_backup(config, "1.2.2", "manual")
        (backup / "work/history.db").write_bytes(b"tampered")
        restore = backup.name
    before = dbfile.read_bytes() if dbfile.exists() else None
    with pytest.raises((ValueError, sqlite3.Error, OSError)):
        protect(config, "1.2.3", restore)
    assert (dbfile.read_bytes() if dbfile.exists() else None) == before


def test_failure_mid_publish_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    before = (data / "work/history.db").read_bytes()
    rename = Path.rename

    def fail(self: Path, target: Path) -> Path:
        if self.name == "history.db" and self.parent.parent.name == "next":
            raise OSError("disk full")
        return rename(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail)
        with pytest.raises(OSError, match="disk full"):
            protect(config, "1.2.2")
    assert (data / "work/history.db").read_bytes() == before
    assert not (data / ".upgrade.json").exists()
    protect(config, "1.2.2")


def test_automatic_retention(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    config["keep"] = 3
    protect(config, "1.2.2")
    manual = create_backup(config, "1.2.2", "manual")
    for i in range(3, 8):
        protect(config, f"1.2.{i}")
    assert manual.exists()
    assert len(list(data.glob("backups/*/manifest.json"))) == 4


def test_reopen_after_power_loss(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    token = "a" * 32
    old = data / (".upgrade-" + token) / "old/work"
    old.mkdir(parents=True)
    (data / "work/history.db").rename(old / "history.db")
    (data / "work/history.db").write_bytes(b"partial")
    (data / ".upgrade.json").write_text(json.dumps({"transaction": token}))
    protect(config, "1.2.2")
    assert HistoryDao(data / "work/history.db").count_batches() == 1


def test_rescue_quarantines_corrupt_database(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    copy = create_backup(config, "1.2.2", "manual")
    (data / "work/history.db").write_bytes(b"broken")
    protect(config, "1.2.2", copy.name)
    assert HistoryDao(data / "work/history.db").count_batches() == 1
    assert next(data.glob(".recovered-*/old/work/history.db")).read_bytes() == b"broken"


def test_switch_copies_new_originals_without_cache(tmp_path: Path) -> None:
    from score_trans.services.storage.relocation import switch_library

    config = fixture(tmp_path)
    protect(config, "1.2.2")
    source = Path(config["dataDir"]) / "originals/f1/原谱.pdf"
    source.write_bytes(b"edited")
    target = tmp_path / "elsewhere"
    config.update(
        configVersion=2,
        pending={"dataDir": str(target), "cacheDir": config["cacheDir"]},
    )
    file = tmp_path / "storage.json"
    file.write_text(json.dumps(config))
    switch_library(file, config, "1.2.2")
    protect(json.loads(file.read_bytes()), "1.2.2")
    assert (
        (target / "originals/f1/原谱.pdf").read_bytes()
        == source.read_bytes()
        == b"edited"
    )


def test_prevent_library_downgrade(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    protect(config, "2.0.0")
    with pytest.raises(ValueError, match="Newer application"):
        protect(config, "1.2.2")


def test_open_legacy_library_only_creates_complete_backups(tmp_path: Path) -> None:
    from score_trans.services.storage.relocation import switch_library

    current = fixture(tmp_path / "current")
    old = fixture(tmp_path / "old")
    protect(current, "1.2.2")
    current.update(configVersion=2, pending={**old, "useData": True, "useCache": True})
    config = tmp_path / "locations.json"
    config.write_text(json.dumps(current))
    switch_library(config, current, "1.2.2")
    protect(json.loads(config.read_bytes()), "1.2.2")
    copies = list(Path(old["dataDir"]).glob("backups/*/manifest.json"))
    assert copies
    for manifest in copies:
        assert (manifest.parent / "originals/f1/原谱.pdf").read_bytes() == b"score"


def test_prune_preserves_untracked_files_and_ignores_broken_manifest(
    tmp_path: Path,
) -> None:
    from score_trans.services.storage.backups import prune

    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    oldest = next(data.glob("backups/*/manifest.json")).parent
    extra = oldest / "notes.txt"
    extra.write_text("keep")
    create_backup(config, "1.2.2", "upgrade")
    prune(data, 1)
    assert extra.read_text() == "keep"
    (oldest / "manifest.json").write_bytes(b"broken")
    protect(config, "1.2.3")
    assert extra.read_text() == "keep"


def test_missing_originals_cannot_produce_a_manual_backup(tmp_path: Path) -> None:
    config = fixture(tmp_path)
    data = Path(config["dataDir"])
    protect(config, "1.2.2")
    (data / "originals").rename(data / "disconnected")
    with pytest.raises(ValueError, match="Missing history or originals"):
        create_backup(config, "1.2.2", "manual")
    assert len(list(data.glob("backups/*/manifest.json"))) == 1
