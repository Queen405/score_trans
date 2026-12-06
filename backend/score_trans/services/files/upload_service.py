from __future__ import annotations

import json
import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from score_trans.config.settings import MAX_UPLOAD_FILE_BYTES

from ...models.common.errors import UploadTooLargeError
from ...models.common.paths import (
    LEGACY_WORK_DIR,
    PROJECT_ROOT,
    USER_CACHE_ROOT,
    USER_WORK_DIR,
)
from ...models.common.protocols import UploadFileLike
from ...models.settings.config import ToolConfig
from .image_info import strip_image_metadata
from ..settings.settings_service import SettingsService


_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: dict[Path, tuple[int, int, dict[str, Path]]] = {}
_MIGRATION_LOCK = threading.Lock()
_MIGRATED_UPLOAD_DIRS: set[Path] = set()
_COPY_CHUNK_BYTES = 1024 * 1024
_ROTATABLE_IMAGE_FORMATS: dict[str, str] = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".bmp": "BMP",
}
_ROTATE_DEGREES: dict[str, int] = {"left": 90, "right": -90}


@dataclass(frozen=True, slots=True)
class UploadPruneResult:
    removed_items: int
    preserved_uploads: int


class UploadService:
    """Manages uploaded files: save, lookup, register, cleanup."""

    def __init__(
        self,
        config: ToolConfig | None = None,
        *,
        max_upload_bytes: int = MAX_UPLOAD_FILE_BYTES,
    ) -> None:
        if max_upload_bytes <= 0:
            raise ValueError("max_upload_bytes must be greater than zero")
        migrate_legacy = config is None
        self.config = config or SettingsService().load()
        self.max_upload_bytes = max_upload_bytes
        work_dir = self.config.work_dir
        if not work_dir.is_absolute():
            work_dir = USER_CACHE_ROOT / work_dir
        self.base_dir = (work_dir / "uploads").resolve()
        if migrate_legacy:
            _migrate_legacy_uploads_once(self.base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self.base_dir / "index.json"
        self._files: dict[str, Path] = {}
        self._lock = threading.Lock()
        self._load_index()

    def _load_index(self) -> None:
        if not self._index_path.exists():
            return

        stat = self._index_path.stat()
        cache_key = (stat.st_mtime_ns, stat.st_size)
        with _INDEX_LOCK:
            cached = _INDEX_CACHE.get(self._index_path)
            if cached and cached[0] == cache_key[0] and cached[1] == cache_key[1]:
                with self._lock:
                    self._files = dict(cached[2])
                return

        try:
            raw = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return

        if not isinstance(raw, dict):
            return

        restored: dict[str, Path] = {}
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue
            path = self._resolve_index_path(Path(value))
            if path.exists():
                restored[key] = path

        with self._lock:
            self._files = restored

        with _INDEX_LOCK:
            _INDEX_CACHE[self._index_path] = (
                cache_key[0],
                cache_key[1],
                dict(restored),
            )

    def _resolve_index_path(self, path: Path) -> Path:
        if path.is_absolute():
            return path.resolve()

        cache_path = USER_CACHE_ROOT / path
        if cache_path.exists():
            return cache_path.resolve()

        project_path = PROJECT_ROOT / path
        if project_path.exists():
            return project_path.resolve()

        return path.resolve()

    def _persist_index(self, *, remove_ids: set[str] | None = None) -> None:
        remove_ids = remove_ids or set()
        # 注意：这里刻意不做 path.exists() 过滤。
        # Windows 上杀毒扫描/句柄占用会让 exists() 瞬时返回 False，
        # 若在落盘时过滤，会把仍然存在的文件永久剔除出 index.json，
        # 导致后续实例启动时索引缺失（历史页面被误判"文件已失效"）。
        # 已删除的条目由 cleanup/prune 的 remove_ids 显式移除，
        # 冗余条目在 get_path 的 exists 检查中自然失效，不会误报存在。
        with self._lock:
            current = {
                file_id: str(path)
                for file_id, path in self._files.items()
                if file_id not in remove_ids
            }

        with _INDEX_LOCK:
            existing = _read_index(self._index_path)
            serializable = {
                **existing,
                **current,
            }
            serializable = {
                file_id: path
                for file_id, path in serializable.items()
                if file_id not in remove_ids
            }

            try:
                tmp_path = self._index_path.with_suffix(".tmp")
                tmp_path.write_text(
                    json.dumps(serializable, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                tmp_path.replace(self._index_path)
                stat = self._index_path.stat()
                _INDEX_CACHE[self._index_path] = (
                    stat.st_mtime_ns,
                    stat.st_size,
                    {file_id: Path(path) for file_id, path in serializable.items()},
                )
            except OSError:
                # Persistence is best-effort; runtime behavior still relies on memory and fallback scan.
                return

        with self._lock:
            self._files = {
                file_id: Path(path) for file_id, path in serializable.items()
            }

    def save(self, upload_file: UploadFileLike) -> str:
        """Save an uploaded file and return its file_id."""
        file_id = uuid.uuid4().hex[:12]
        file_dir = self.base_dir / file_id
        file_dir.mkdir(parents=True, exist_ok=True)

        filename = upload_file.filename or "upload"
        # Sanitize filename
        safe_name = Path(filename).name
        target = file_dir / safe_name

        try:
            with target.open("wb") as output:
                _copy_upload_bounded(
                    upload_file.file,
                    output,
                    source_name=filename,
                    max_bytes=self.max_upload_bytes,
                )
            strip_image_metadata(target)
        except Exception:
            shutil.rmtree(file_dir, ignore_errors=True)
            raise

        with self._lock:
            self._files[file_id] = target
        self._persist_index()
        return file_id

    def register(self, path: Path) -> str:
        """Register an existing local file and return its file_id."""
        file_id = self._register_one(path)
        self._persist_index()
        return file_id

    def register_many(self, paths: list[Path]) -> list[str]:
        """Register several files, persisting the index only once.

        ``register`` rewrites the whole index per call, so registering a batch
        of pages costs O(files x index size). A single persist at the end keeps
        the same on-disk result at O(files + index size).
        """
        if not paths:
            return []
        file_ids = [self._register_one(path) for path in paths]
        self._persist_index()
        return file_ids

    def _register_one(self, path: Path) -> str:
        """Copy one file into the upload store without touching the index."""
        src_path = self._resolve_index_path(Path(path))
        if not src_path.exists():
            raise FileNotFoundError(f"文件不存在，无法注册：{src_path}")

        file_id = uuid.uuid4().hex[:12]
        file_dir = self.base_dir / file_id
        file_dir.mkdir(parents=True, exist_ok=True)

        safe_name = Path(src_path.name).name or "file"
        target = file_dir / safe_name

        if src_path.resolve() != target.resolve():
            if src_path.parent == self.base_dir:
                shutil.move(str(src_path), str(target))
            else:
                shutil.copy2(src_path, target)

        with self._lock:
            self._files[file_id] = target
        return file_id

    def rotate_image(self, file_id: str, direction: str) -> tuple[str, Path]:
        """Rotate an uploaded image 90 degrees and register the result as a new file."""
        source = self.get_path(file_id)
        if source is None:
            raise FileNotFoundError(f"文件不存在：{file_id}")

        suffix = source.suffix.lower()
        if suffix not in _ROTATABLE_IMAGE_FORMATS:
            raise ValueError("只有图片文件支持旋转")
        degrees = _ROTATE_DEGREES.get(direction)
        if degrees is None:
            raise ValueError(f"不支持的旋转方向：{direction}")

        try:
            from PIL import Image, ImageOps
        except ImportError as exc:
            raise RuntimeError("图片旋转依赖不可用") from exc

        file_dir: Path | None = None
        try:
            with Image.open(source) as image:
                image_format = (image.format or "").upper()
                if image_format not in _ROTATABLE_IMAGE_FORMATS.values():
                    image_format = _ROTATABLE_IMAGE_FORMATS[suffix]
                oriented = ImageOps.exif_transpose(image)
                rotated = oriented.rotate(degrees, expand=True)
                if image_format == "JPEG" and rotated.mode not in {"RGB", "L", "CMYK"}:
                    rotated = rotated.convert("RGB")

                file_id_new = uuid.uuid4().hex[:12]
                file_dir = self.base_dir / file_id_new
                file_dir.mkdir(parents=True, exist_ok=True)
                target = file_dir / source.name
                save_kwargs: dict[str, object] = {}
                if image_format in {"JPEG", "WEBP"}:
                    save_kwargs["quality"] = 95
                elif image_format == "PNG":
                    save_kwargs["optimize"] = True
                rotated.save(target, format=image_format, **save_kwargs)
        except Exception:
            if file_dir is not None:
                shutil.rmtree(file_dir, ignore_errors=True)
            raise

        with self._lock:
            self._files[file_id_new] = target
        self._persist_index()
        return file_id_new, target

    def get_path(self, file_id: str) -> Path | None:
        """Look up a file_id and return the local Path, or None."""
        with self._lock:
            path = self._files.get(file_id)

        if path and path.exists():
            return path

        if path and not path.exists():
            with self._lock:
                self._files.pop(file_id, None)
            self._persist_index()

        fallback_dir = self.base_dir / file_id
        if not fallback_dir.is_dir():
            return None

        candidates = sorted(
            (p for p in fallback_dir.iterdir() if p.is_file()), key=lambda p: p.name
        )
        if not candidates:
            return None

        restored = candidates[0]
        with self._lock:
            self._files[file_id] = restored
        self._persist_index()
        return restored

    def cleanup(self, file_id: str) -> None:
        """Remove a file entry and its upload directory if applicable."""
        with self._lock:
            path = self._files.pop(file_id, None)
        self._persist_index(remove_ids={file_id})

        if path is None:
            return

        # Only delete upload subdirectories, not arbitrary paths
        if path.parent.parent == self.base_dir and path.parent != self.base_dir:
            shutil.rmtree(path.parent, ignore_errors=True)

    def prune_unreferenced(self, referenced_file_ids: set[str]) -> UploadPruneResult:
        """Remove upload directories not retained by history and refresh the index."""
        removed_ids: set[str] = set()
        preserved: dict[str, Path] = {}

        for child in self.base_dir.iterdir():
            if child.name in {"index.json", "index.tmp"}:
                continue
            if child.name in referenced_file_ids:
                candidate = _first_file(child)
                if candidate is not None:
                    preserved[child.name] = candidate
                continue
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except OSError:
                continue
            removed_ids.add(child.name)

        with self._lock:
            for file_id in removed_ids:
                self._files.pop(file_id, None)
            self._files.update(preserved)
        self._persist_index(remove_ids=removed_ids)
        return UploadPruneResult(
            removed_items=len(removed_ids),
            preserved_uploads=len(preserved),
        )

    def exists_many(self, file_ids: list[str]) -> dict[str, bool]:
        """Return existence for multiple file IDs with one UploadService/index load."""
        return {file_id: self.get_path(file_id) is not None for file_id in file_ids}


def _first_file(path: Path) -> Path | None:
    if path.is_file():
        return path
    if not path.is_dir():
        return None
    return next(
        iter(
            sorted(
                (child for child in path.iterdir() if child.is_file()),
                key=lambda p: p.name,
            )
        ),
        None,
    )


def _copy_upload_bounded(
    source: BinaryIO,
    output: BinaryIO,
    *,
    source_name: str,
    max_bytes: int,
) -> int:
    total = 0
    while True:
        chunk = source.read(_COPY_CHUNK_BYTES)
        if not chunk:
            return total
        total += len(chunk)
        if total > max_bytes:
            raise UploadTooLargeError(
                f"文件 {source_name} 超过上传大小上限 {max_bytes} bytes"
            )
        output.write(chunk)


def _read_index(index_path: Path) -> dict[str, str]:
    if not index_path.exists():
        return {}
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        key: value
        for key, value in raw.items()
        if isinstance(key, str) and isinstance(value, str)
    }


def _migrate_legacy_uploads(target: Path) -> None:
    for legacy in (LEGACY_WORK_DIR / "uploads", USER_WORK_DIR / "uploads"):
        if not legacy.is_dir() or _same_path(target, legacy):
            continue

        target.mkdir(parents=True, exist_ok=True)
        try:
            for child in legacy.iterdir():
                if child.name == "index.json":
                    continue
                destination = target / child.name
                if destination.exists():
                    continue
                if child.is_dir():
                    shutil.copytree(child, destination)
                elif child.is_file():
                    shutil.copy2(child, destination)
        except OSError:
            continue


def _migrate_legacy_uploads_once(target: Path) -> None:
    resolved_target = target.resolve()
    with _MIGRATION_LOCK:
        if resolved_target in _MIGRATED_UPLOAD_DIRS:
            return
        _migrate_legacy_uploads(resolved_target)
        _MIGRATED_UPLOAD_DIRS.add(resolved_target)


def _same_path(left: Path, right: Path) -> bool:
    try:
        return left.resolve() == right.resolve()
    except OSError:
        return False
