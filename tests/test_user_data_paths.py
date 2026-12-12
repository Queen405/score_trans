from __future__ import annotations

from pathlib import Path

from score_trans.config import CONFIG_DIR as PUBLIC_CONFIG_DIR
from score_trans.models.common import paths
from score_trans.models.common.paths import (
    CONFIG_DIR,
    USER_DATA_DIR_NAME,
)


def test_config_directory_is_owned_by_the_path_model() -> None:
    assert PUBLIC_CONFIG_DIR == CONFIG_DIR
    assert CONFIG_DIR.name == "config"
    assert CONFIG_DIR.parent.name == "score_trans"


def test_user_data_directory_name_is_corrected() -> None:
    assert USER_DATA_DIR_NAME == ".score_trans"


def test_resolving_data_root_has_no_filesystem_side_effects(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "new"
    monkeypatch.setenv("SCORE_TRANS_DATA_DIR", str(target))
    assert paths._resolve_user_data_root() == target
    assert not target.exists()
