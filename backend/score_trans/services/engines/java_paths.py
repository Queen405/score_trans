"""Keep the Windows Java launcher's runtime and classpath representable in ANSI."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def _short_path(path: Path) -> Path:
    import ctypes

    short = ctypes.windll.kernel32.GetShortPathNameW
    length = short(str(path), None, 0)
    if length:
        buffer = ctypes.create_unicode_buffer(length)
        if 0 < short(str(path), buffer, length) < length:
            return Path(buffer.value)
    return path


def _link_or_copy(source: Path, target: Path) -> None:
    from shutil import copyfile

    try:
        target.hardlink_to(source)
    except OSError:
        # Engine storage and TEMP can live on different volumes.
        copyfile(source, target)


def _stage_runtime(path: Path, base: Path) -> None:
    for folder in ("bin", "lib", "conf"):
        for source in (path / folder).rglob("*"):
            if source.is_file():
                target = base / source.relative_to(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                _link_or_copy(source, target)


@contextmanager
def launcher_directory(path: Path, *, jars_only: bool = False) -> Iterator[Path]:
    """The JVM resolves junctions before loading both native libraries and jars."""
    if sys.platform != "win32" or str(path).isascii():
        yield path
        return

    with TemporaryDirectory(prefix="st-java-") as tmp:
        base = Path(tmp)
        if jars_only:
            for jar in path.glob("*.jar"):
                _link_or_copy(jar, base / jar.name)
        else:
            _stage_runtime(path, base)
        yield base if str(base).isascii() else _short_path(base)
