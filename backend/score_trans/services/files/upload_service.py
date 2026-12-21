from __future__ import annotations

import json
import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from score_trans.config.settings import MAX_UPLOAD_FILE_BYTES

from ...models.common.errors import MissingFileError, UploadTooLargeError
from ...config.paths import (
    USER_CACHE_ROOT,
    ORIGINALS,
)
from ...models.common.protocols import UploadFileLike
from ...models.settings.config import ToolConfig
from ..settings.settings_service import SettingsService
from .image_info import strip_image_metadata

# 同一进程的上传、转换和清理可能来自不同服务实例。打开的文件随会话保留，显式删除时释放。
_SESSION_FILES: set[Path] = set()
_INDEX_LOCK = threading.Lock()
# 尚未注册的分页图和映射可能正由另一个请求写入。只清理以前会话留下的暂存目录。
_OUTPUT_DIR = f".writing-{uuid.uuid4().hex}"
_INDEX_CACHE: dict[Path, tuple[int, int, dict[str, Path]]] = {}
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
        self.config = config or SettingsService().load()
        self.max_upload_bytes = max_upload_bytes
        work_dir = self.config.work_dir
        if not work_dir.is_absolute():
            work_dir = USER_CACHE_ROOT / work_dir
        self.base_dir = (
            Path(ORIGINALS) if ORIGINALS else (work_dir / "uploads").resolve()
        )
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self.base_dir / "index.json"
        self._files: dict[str, Path] = {}
        self._lock = threading.Lock()
        self._load_index()

    def output_path(self, suffix: str) -> Path:
        """为当前会话分配暂存路径。注册时连同同名的分页文件分别移入正式目录。"""
        staging = self.base_dir / _OUTPUT_DIR
        staging.mkdir(exist_ok=True)
        return staging / f"{uuid.uuid4().hex[:12]}{suffix}"

    def _reserve(self, file_id: str) -> Path:
        """先登记后建目录，避免并行清理把尚未写入历史的源页当作孤立文件。"""
        folder = self.base_dir / file_id
        with _INDEX_LOCK:
            _SESSION_FILES.add(folder)
        return folder

    def _load_index(self) -> None:
        with _INDEX_LOCK:
            try:
                stat = self._index_path.stat()
            except OSError:
                return
            cache_key = (stat.st_mtime_ns, stat.st_size)
            cached = _INDEX_CACHE.get(self._index_path)
            if cached and cached[0] == cache_key[0] and cached[1] == cache_key[1]:
                self._files = dict(cached[2])
            else:
                # Path resolution and validation can hit the filesystem on
                # Windows. Do them only when the caller requests that ID.
                self._files = {
                    key: Path(value)
                    for key, value in _read_index(self._index_path).items()
                }
                _INDEX_CACHE[self._index_path] = (*cache_key, dict(self._files))

    def _persist_index(
        self, *, upsert_ids: set[str] | None = None, remove_ids: set[str] | None = None
    ) -> None:
        remove_ids = remove_ids or set()
        upsert_ids = upsert_ids or set()
        # 注意：这里刻意不做 path.exists() 过滤。
        # Windows 上杀毒扫描/句柄占用会让 exists() 瞬时返回 False，
        # 若在落盘时过滤，会把仍然存在的文件永久剔除出 index.json，
        # 导致后续实例启动时索引缺失（历史页面被误判"文件已失效"）。
        # 已删除的条目由 cleanup/prune 的 remove_ids 显式移除，
        # 冗余条目在 get_path 的 exists 检查中自然失效，不会误报存在。
        with _INDEX_LOCK:
            with self._lock:
                current = {
                    file_id: str(self._files[file_id])
                    for file_id in upsert_ids
                    if file_id in self._files
                }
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
                for file_id, path in serializable.items():
                    self._files.setdefault(file_id, Path(path))

    def save(self, upload_file: UploadFileLike) -> str:
        """Save an uploaded file and return its file_id."""
        file_id = uuid.uuid4().hex[:12]
        file_dir = self._reserve(file_id)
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
        self._persist_index(upsert_ids={file_id})
        return file_id

    def register(self, path: Path) -> str:
        """Register an existing local file and return its file_id."""
        file_id = self._register_one(path)
        self._persist_index(upsert_ids={file_id})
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
        self._persist_index(upsert_ids=set(file_ids))
        return file_ids

    def _register_one(self, path: Path) -> str:
        """Copy one file into the upload store without touching the index."""
        src_path = Path(path).resolve()
        if not src_path.exists():
            raise FileNotFoundError(f"文件不存在，无法注册：{src_path}")

        file_id = uuid.uuid4().hex[:12]
        file_dir = self._reserve(file_id)
        file_dir.mkdir(parents=True, exist_ok=True)

        safe_name = Path(src_path.name).name or "file"
        target = file_dir / safe_name

        if src_path.resolve() != target.resolve():
            if src_path.parent in {self.base_dir, self.base_dir / _OUTPUT_DIR}:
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
            raise MissingFileError(file_id)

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
                file_dir = self._reserve(file_id_new)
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
        self._persist_index(upsert_ids={file_id_new})
        return file_id_new, target

    def get_path(self, file_id: str) -> Path | None:
        """检查文件和取得使用权共用一把锁，避免返回后文件恰好被清理。"""
        if (
            not file_id
            or file_id in {".", ".."}
            or Path(file_id).name != file_id
            or file_id == _OUTPUT_DIR
        ):
            return None
        folder = self.base_dir / file_id
        with _INDEX_LOCK:
            with self._lock:
                path = self._files.get(file_id)
            if path is not None:
                resolved = path.resolve()
                if resolved.parent in (folder, self.base_dir) and resolved.is_file():
                    _SESSION_FILES.add(folder)
                    return resolved
            # 同进程其他请求可能刚刚注册了文件，当前实例的索引还没有该条目。
            restored = _first_file(folder) if folder.is_dir() else None
            if restored is None or restored.resolve().parent != folder:
                return None
            _SESSION_FILES.add(folder)
            with self._lock:
                self._files[file_id] = restored
        self._persist_index(upsert_ids={file_id})
        return restored

    def cleanup(self, file_id: str) -> None:
        """Remove a file entry and its upload directory if applicable."""
        with self._lock:
            path = self._files.pop(file_id, None)
        with _INDEX_LOCK:
            _SESSION_FILES.discard(self.base_dir / file_id)
        self._persist_index(remove_ids={file_id})

        if path is None:
            return

        path = path.resolve()
        # Only delete upload subdirectories, not arbitrary paths
        if path.parent.parent == self.base_dir and path.parent != self.base_dir:
            shutil.rmtree(path.parent, ignore_errors=True)

    def prune_unreferenced(self, referenced_file_ids: set[str]) -> UploadPruneResult:
        """Remove upload directories not retained by history and refresh the index."""
        removed_ids: set[str] = set()
        preserved: dict[str, Path] = {}

        for child in self.base_dir.iterdir():
            if child.name in {"index.json", "index.tmp", _OUTPUT_DIR}:
                continue
            with _INDEX_LOCK:
                if child in _SESSION_FILES or child.name in referenced_file_ids:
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
        self._persist_index(upsert_ids=set(preserved), remove_ids=removed_ids)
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
            raise UploadTooLargeError(max_bytes, source_name)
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
