"""重启时切换当前工作目录，旧目录只读，任何一步失败均保留原配置。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from score_trans.exec.relocate import relocate


def request(tmp_path: Path) -> Path:
    old = tmp_path / "current"
    new = tmp_path / "next"
    config = tmp_path / "storage-paths.json"

    def locations(root: Path) -> dict[str, str]:
        return {"dataDir": str(root), "cacheDir": str(root / "cache")}

    config.write_text(
        json.dumps({**locations(old), "pending": locations(new)}), encoding="utf-8"
    )
    (old / "work").mkdir(parents=True)
    upload = old / "cache/uploads/f1/score.svg"
    upload.parent.mkdir(parents=True)
    upload.write_text("svg")
    return config


def test_change_reads_committed_wal_and_preserves_source(tmp_path: Path) -> None:
    config = request(tmp_path)
    unfinished = tmp_path / "current/cache/uploads/.writing-01/page.svg"
    unfinished.parent.mkdir()
    unfinished.write_text("partial")
    old = tmp_path / "current/work/history.db"
    with closing(sqlite3.connect(old)) as source:
        source.execute("PRAGMA journal_mode=WAL")
        source.execute("CREATE TABLE batch(name TEXT)")
        source.execute("INSERT INTO batch VALUES ('final edit')")
        source.commit()
        assert Path(f"{old}-wal").is_file()
        relocate(str(config))
        assert source.execute("SELECT count(*) FROM batch").fetchone()[0] == 1
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert "pending" not in saved
    assert Path(saved["dataDir"]) == tmp_path / "next"
    with closing(sqlite3.connect(tmp_path / "next/work/history.db")) as db:
        assert db.execute("SELECT name FROM batch").fetchone()[0] == "final edit"
    assert (tmp_path / "next/cache/uploads/f1/score.svg").read_text() == "svg"
    assert not (tmp_path / "next/cache/uploads/.writing-01").exists()
    assert unfinished.read_text() == "partial"


def test_copy_fault_or_config_write_failure_does_not_switch(tmp_path: Path) -> None:
    config = request(tmp_path)
    before = config.read_bytes()
    for operation in ("shutil.copy2", "pathlib.Path.replace"):
        with (
            patch(operation, side_effect=OSError("disk full")),
            pytest.raises(OSError, match="disk full"),
        ):
            relocate(str(config))
        assert config.read_bytes() == before
        assert not (tmp_path / "next/work").exists()
        assert not (tmp_path / "next/cache/uploads").exists()
    relocate(str(config))
    assert "pending" not in json.loads(config.read_bytes())


def test_conflicting_target_is_never_overwritten(tmp_path: Path) -> None:
    config = request(tmp_path)
    target = tmp_path / "next/work/history.db"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"other")
    with pytest.raises(FileExistsError):
        relocate(str(config))
    assert target.read_bytes() == b"other"
    assert "pending" in json.loads(config.read_bytes())


def test_nested_source_and_destination_are_rejected(tmp_path: Path) -> None:
    config = request(tmp_path)
    data = json.loads(config.read_bytes())
    data["pending"]["dataDir"] = str(tmp_path / "current/work/child")
    config.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="嵌套"):
        relocate(str(config))
    assert not (tmp_path / "current/work/child").exists()


def open_existing(config: Path) -> Path:
    data = json.loads(config.read_bytes())
    data["pending"].update(useData=True, useCache=True)
    config.write_text(json.dumps(data), encoding="utf8")
    root = Path(data["pending"]["dataDir"])
    (root / "work").mkdir(parents=True)
    (root / "cache/uploads/abc").mkdir(parents=True)
    (root / "cache/uploads/abc/old.svg").write_bytes(b"old")
    return root / "work/history.db"


def test_restore_legacy_with_original_pages(tmp_path: Path) -> None:
    from score_trans.dao.history.history_dao import HistoryDao

    config = request(tmp_path)
    target = open_existing(config)
    HistoryDao(target)
    with closing(sqlite3.connect(target)) as db, db:
        for table, names in {
            "history_page": ["issues_json", "display_name", "notation_options"],
            "history_batch": [
                "display_name",
                "render_layout_override",
                "manual_jianpu_id",
                "pending_jianpu_page_ids",
            ],
        }.items():
            if table == "history_batch":
                db.execute("DROP INDEX idx_history_batch_display_name")
                db.execute("DROP INDEX idx_history_manual_jianpu_id")
            for name in names:
                db.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
        db.execute("PRAGMA user_version = 12")
        db.execute(
            "INSERT INTO history_batch (id, jianpu_text) VALUES (1, '1 2 3 4 |')"
        )
        db.execute("INSERT INTO history_page (batch_id,input_file_id) VALUES (1,'abc')")
    relocate(str(config))
    assert HistoryDao(target).count_batches() == 1
    with closing(sqlite3.connect(target)) as db:
        assert (
            db.execute("SELECT jianpu_text FROM history_batch").fetchone()[0]
            == "1 2 3 4 |"
        )
        assert (
            db.execute("SELECT input_file_id FROM history_page").fetchone()[0] == "abc"
        )
    backup = next(target.parent.glob("history.before-switch-*.bak"))
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 12
    assert (tmp_path / "next/cache/uploads/abc/old.svg").read_bytes() == b"old"
    assert not (tmp_path / "next/cache/uploads/f1").exists()
    assert (tmp_path / "current/cache/uploads/f1/score.svg").read_text() == "svg"
    active = json.loads(config.read_bytes())
    assert active["protectUploads"] is True
    assert (
        "pending" not in active and "useData" not in active and "useCache" not in active
    )


def test_invalid_existing_never_becomes_active(tmp_path: Path) -> None:
    config = request(tmp_path)
    target = open_existing(config)
    target.write_bytes(b"not a database")
    before = config.read_bytes()
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        relocate(str(config))
    assert config.read_bytes() == before
    assert target.read_bytes() == b"not a database"


def test_reused_cache_protects_files_of_other_libraries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from score_trans.services.storage import cache_service

    config = request(tmp_path)
    data = json.loads(config.read_bytes())
    data["pending"]["cacheDir"] = data["cacheDir"]
    config.write_text(json.dumps(data), encoding="utf8")
    relocate(str(config))
    saved = json.loads(config.read_bytes())
    monkeypatch.setattr(cache_service, "PROTECT_UPLOADS", saved["protectUploads"])
    cache = Path(saved["cacheDir"])
    (cache / "pipeline").mkdir()
    (cache / "pipeline" / "tmp").write_text("tmp")
    cache_service.CacheService(cache_dir=cache).clear()
    assert (cache / "uploads/f1/score.svg").read_text() == "svg"
    assert not (cache / "pipeline").exists()


def test_unreadable_companion_prevents_switch(tmp_path: Path) -> None:
    from score_trans.dao.history.history_dao import HistoryDao

    config = request(tmp_path)
    target = open_existing(config)
    HistoryDao(target)
    (target.parent / "settings.db").write_bytes(b"corrupt")
    before = config.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        relocate(str(config))
    assert config.read_bytes() == before


def test_migrated_cache_uses_its_own_files(tmp_path: Path) -> None:
    from score_trans.models.settings.config import ToolConfig
    from score_trans.services.files.upload_service import UploadService

    config = request(tmp_path)
    source = tmp_path / "current/cache/uploads"
    (source / "flat.svg").write_text("flat")
    index = {"flat": str(source / "flat.svg"), "f1": str(source / "f1/score.svg")}
    (source / "index.json").write_text(json.dumps(index))
    relocate(str(config))
    target = tmp_path / "next/cache"
    uploads = UploadService(ToolConfig(work_dir=target))
    assert uploads.get_path("flat") == target / "uploads/flat/flat.svg"
    assert uploads.get_path("f1") == target / "uploads/f1/score.svg"
    # An old absolute index path from a copied cache must not override the selected folder.
    (target / "uploads/index.json").write_text(json.dumps(index))
    assert (
        UploadService(ToolConfig(work_dir=target)).get_path("f1")
        == target / "uploads/f1/score.svg"
    )
