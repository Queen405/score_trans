from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from score_trans.config import CONFIG_DIR
from score_trans.config.paths import USER_DATA_DIR_NAME
from score_trans.utils.installation import PROJECT_ROOT


def test_developer_installation_resolves_backend_config() -> None:
    assert CONFIG_DIR == PROJECT_ROOT / "backend" / "score_trans" / "config"
    assert USER_DATA_DIR_NAME == ".score_trans"


def test_configured_roots_are_resolved_without_creating_directories(
    tmp_path: Path,
) -> None:
    script = """
import os
from pathlib import Path
from score_trans.config import paths

root = Path(os.environ["SCORE_TRANS_DATA_DIR"])
cache = Path(os.environ["SCORE_TRANS_CACHE_DIR"])
assert paths.USER_DATA_ROOT == root and paths.USER_CACHE_ROOT == cache
assert paths.SETTINGS_DB == root / "work/settings.db"
assert paths.HISTORY_DB == root / "work/history.db"
assert paths.TASKS_DB == root / "work/tasks.db"
assert paths.CHAT_DB == root / "work/ai_chat.db"
assert not root.exists() and not cache.exists()
"""
    env = dict(
        os.environ,
        SCORE_TRANS_DATA_DIR=str(tmp_path / "data"),
        SCORE_TRANS_CACHE_DIR=str(tmp_path / "cache"),
        PYTHONPATH=str(PROJECT_ROOT / "backend"),
    )
    subprocess.run([sys.executable, "-c", script], env=env, check=True)
