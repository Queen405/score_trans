from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from score_trans.config.settings import (
    AUDIVERIS_AUTO_UPSCALE,
    AUDIVERIS_BINARIZATION_THRESHOLD,
    AUDIVERIS_CONSTANTS,
    AUDIVERIS_EXTRA_ARGS,
    AUDIVERIS_FORCE,
    AUDIVERIS_MAX_HEAP,
    AUDIVERIS_MAX_PIXEL_COUNT,
    AUDIVERIS_MIN_IMAGE_EDGE,
    AUDIVERIS_PATH,
    AUDIVERIS_SAVE,
    AUDIVERIS_SHEETS,
    AUDIVERIS_STEP,
    AUDIVERIS_SWAP,
    AUDIVERIS_TRANSCRIBE,
    JAVA_HOME,
    WORK_DIR,
)

from ...dao.settings.settings_dao import SettingsDao
from ...config.paths import DESKTOP_CACHE, USER_CACHE_ROOT
from ...utils.installation import (
    PROJECT_ROOT,
    gradlew_script_name,
    java_binary_name,
)
from ...models.settings.config import (
    ToolConfig,
)
from ...models.settings.schemas import SettingsUpdateRequest
from ...models.settings.snapshot import SettingsSnapshot
from .changes import apply_settings
from .defaults import configured_settings_dao

_LOCAL_AUDIVERIS_DIR = PROJECT_ROOT / "third_party" / "audiveris"
_LOCAL_AUDIVERIS_GRADLE = _LOCAL_AUDIVERIS_DIR / gradlew_script_name()

# build-app.py 用 jlink 生成的 Java 运行时。
_BUNDLED_JDK = PROJECT_ROOT / "third_party" / "jre" / "jdk"


def _default_audiveris_path() -> str:
    if AUDIVERIS_PATH:
        return AUDIVERIS_PATH
    bundled_jar = _LOCAL_AUDIVERIS_DIR / "lib" / "audiveris.jar"
    if bundled_jar.is_file():
        return str(bundled_jar)
    return (
        str(_LOCAL_AUDIVERIS_GRADLE)
        if _LOCAL_AUDIVERIS_GRADLE.exists()
        else "audiveris"
    )


def _resolve_audiveris_path(stored: str) -> str:
    default = _default_audiveris_path()
    if stored:
        path = Path(stored).resolve()
        if (
            path.name == gradlew_script_name()
            and path.parent != _LOCAL_AUDIVERIS_DIR.resolve()
            and path.parent.parts[-2:] == ("third_party", "audiveris")
            and (path.parents[2] / "backend" / "score_trans").is_dir()
            and default != "audiveris"
            and Path(default).is_file()
        ):
            # A shared settings database can contain the bundled launcher from another checkout.
            return default
    return _resolve_existing_path(stored, default)


def _default_java_home() -> str:
    """优先使用环境变量配置，否则自动探测内置 Java 25 运行时。"""
    if JAVA_HOME:
        return JAVA_HOME
    if _BUNDLED_JDK.exists() and (_BUNDLED_JDK / "bin" / java_binary_name()).exists():
        return str(_BUNDLED_JDK)
    # 最后尝试系统 PATH 中的 java
    return ""


def _default_work_dir() -> Path:
    if WORK_DIR:
        return _resolve_work_dir(WORK_DIR)
    return USER_CACHE_ROOT


def _resolve_work_dir(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    if path == Path("work"):
        return USER_CACHE_ROOT
    return USER_CACHE_ROOT / path


def _resolve_existing_path(stored: str | None, default: str) -> str:
    if stored and Path(stored).exists():
        return stored
    return default


class SettingsService:
    def __init__(self, dao: SettingsDao | None = None) -> None:
        self.dao = dao or configured_settings_dao()

    def load(self) -> ToolConfig:
        return tool_config(self.get_all())

    def get_all(self) -> SettingsSnapshot:
        return self.dao.get_all()

    @contextmanager
    def update(self, req: SettingsUpdateRequest) -> Iterator[SettingsSnapshot]:
        with self.dao.edit() as values:
            apply_settings(values, req)
            if (
                req.copista_confidence is not None
                or req.copista_candidate_floor is not None
            ):
                _, floor = _copista_thresholds(values)
                values["copista_candidate_floor"] = str(floor)
            yield values

    def get_bool(self, key: str, default: bool = False) -> bool:
        return self.get_all().get_bool(key, default)

    def omr_max_parallel_pages(self) -> int:
        return self.get_all().omr_max_parallel_pages()

    def set(self, key: str, value: str) -> None:
        self.dao.set(key, value)


def _copista_thresholds(values: SettingsSnapshot) -> tuple[int, float]:
    confidence = min(50, max(1, values.get_int("copista_confidence", 5)))
    floor = values.get_float("copista_candidate_floor", 1.0)
    return confidence, min(confidence - 0.1, max(0.1, round(floor, 1)))


def tool_config(values: SettingsSnapshot) -> ToolConfig:
    confidence, floor = _copista_thresholds(values)
    return ToolConfig(
        audiveris_path=_resolve_audiveris_path(values.get("audiveris_path")),
        java_home=_resolve_existing_path(values.get("java_home"), _default_java_home()),
        work_dir=_resolve_work_dir(
            DESKTOP_CACHE or values.get("work_dir") or _default_work_dir()
        ),
        audiveris_step=AUDIVERIS_STEP,
        audiveris_force=AUDIVERIS_FORCE,
        audiveris_save=AUDIVERIS_SAVE,
        audiveris_swap=AUDIVERIS_SWAP,
        audiveris_transcribe=AUDIVERIS_TRANSCRIBE,
        audiveris_sheets=AUDIVERIS_SHEETS,
        audiveris_constants=AUDIVERIS_CONSTANTS,
        audiveris_extra_args=AUDIVERIS_EXTRA_ARGS,
        audiveris_max_heap=values.get("audiveris_max_heap") or AUDIVERIS_MAX_HEAP,
        audiveris_max_pixel_count=values.get("audiveris_max_pixel_count")
        or AUDIVERIS_MAX_PIXEL_COUNT,
        audiveris_scan_extra_candidates=values.get_bool(
            "audiveris_scan_extra_candidates", True
        ),
        audiveris_step_timeout_seconds=values.get_int(
            "audiveris_step_timeout_seconds", 120
        ),
        audiveris_binarization_threshold=values.get_int(
            "audiveris_binarization_threshold", AUDIVERIS_BINARIZATION_THRESHOLD
        ),
        pdf_upload_dpi=values.get_int("pdf_upload_dpi", 0),
        copista_confidence=confidence,
        copista_candidate_floor=floor,
        copista_candidates=values.get_bool("copista_candidates"),
        copista_attention=values.get_bool("copista_attention"),
        audiveris_auto_upscale=values.get_bool(
            "audiveris_auto_upscale", AUDIVERIS_AUTO_UPSCALE
        ),
        audiveris_min_image_edge=values.get_int(
            "audiveris_min_image_edge", AUDIVERIS_MIN_IMAGE_EDGE
        ),
        enable_omr_ocr=values.get_bool("enable_omr_ocr", False),
        jianpu_measure_duration_check=values.get_bool(
            "jianpu_measure_duration_check", True
        ),
    )
