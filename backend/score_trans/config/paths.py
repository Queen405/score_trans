"""只在加载配置时解析目录，不创建文件，也不移动已有数据。"""

from __future__ import annotations

import os
from pathlib import Path

USER_DATA_DIR_NAME = ".score_trans"


def _directory(value: str, default: Path) -> Path:
    return Path(value).expanduser().resolve() if value else default.resolve()


USER_DATA_ROOT = _directory(
    os.getenv("SCORE_TRANS_DATA_DIR", "").strip(), Path.home() / USER_DATA_DIR_NAME
)
USER_CACHE_ROOT = _directory(
    os.getenv("SCORE_TRANS_CACHE_DIR", "").strip(), USER_DATA_ROOT / "cache"
)
PROTECT_UPLOADS = os.getenv("SCORE_TRANS_PROTECT_UPLOADS", "0") == "1"
DESKTOP_CACHE = os.getenv("SCORE_TRANS_DESKTOP_CACHE", "")
EXPORT_ROOT = os.getenv("SCORE_TRANS_EXPORT_DIR", "")
ORIGINALS = os.getenv("SCORE_TRANS_ORIGINALS", "")
USER_WORK_DIR = USER_DATA_ROOT / "work"

HISTORY_DB = USER_WORK_DIR / "history.db"
TASKS_DB = USER_WORK_DIR / "tasks.db"
CHAT_DB = USER_WORK_DIR / "ai_chat.db"
SETTINGS_DB = USER_WORK_DIR / "settings.db"
