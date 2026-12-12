from __future__ import annotations

import os
import sys
from pathlib import Path

USER_DATA_DIR_ENV = "SCORE_TRANS_DATA_DIR"
CACHE_DIR_ENV = "SCORE_TRANS_CACHE_DIR"
USER_DATA_DIR_NAME = ".score_trans"
CACHE_DIR_NAME = "cache"

if getattr(sys, "frozen", False):
    # PyInstaller 打包模式：可执行文件位于 <app>/resources/backend/
    # PROJECT_ROOT 指向 <app>/resources/，与开发模式的项目根目录等价
    CONFIG_DIR = Path(sys.executable).resolve().parent
    PROJECT_ROOT = Path(sys.executable).resolve().parent.parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[4]
    CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def java_binary_name() -> str:
    """JDK bin/ 下的 java 可执行文件名（Windows 带 .exe，其他平台无后缀）。"""
    return "java.exe" if sys.platform == "win32" else "java"


def gradlew_script_name() -> str:
    """Gradle wrapper 脚本名（Windows 用 .bat，其他平台用 sh 版）。"""
    return "gradlew.bat" if sys.platform == "win32" else "gradlew"


def _resolve_user_data_root() -> Path:
    """只解析当前数据目录。导入路径常量时不读写任何历史文件。"""
    configured = os.getenv(USER_DATA_DIR_ENV, "").strip()
    return (
        Path(configured).expanduser()
        if configured
        else Path.home() / USER_DATA_DIR_NAME
    ).resolve()


def _resolve_cache_root() -> Path:
    configured = os.getenv(CACHE_DIR_ENV, "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return USER_DATA_ROOT / CACHE_DIR_NAME


USER_DATA_ROOT = _resolve_user_data_root()
USER_CACHE_ROOT = _resolve_cache_root()
USER_WORK_DIR = USER_DATA_ROOT / "work"
