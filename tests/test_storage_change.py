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
