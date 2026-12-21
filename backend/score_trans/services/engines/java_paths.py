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


@contextmanager
def launcher_directory(path: Path) -> Iterator[Path]:
    """A junction is local to one launch. Never resolve the alias before CreateProcess."""
    if sys.platform != "win32" or str(path).isascii():
        yield path
        return
    import _winapi

    with TemporaryDirectory(prefix="st-java-") as tmp:
        base = Path(tmp)
        if not str(base).isascii():
            base = _short_path(base)
        alias = base / "runtime"
        _winapi.CreateJunction(str(path.resolve(strict=True)), str(alias))
        try:
            yield alias
        finally:
            alias.rmdir()


@contextmanager
def launcher_classpath(lib: Path) -> Iterator[Path]:
    """Java canonicalizes directory junctions before loading classes, so link the jars."""
    if sys.platform != "win32" or str(lib).isascii():
        yield lib
        return
    from shutil import copyfile

    with TemporaryDirectory(prefix="st-jars-") as tmp:
        base = Path(tmp)
        for jar in lib.glob("*.jar"):
            target = base / jar.name
            try:
                target.hardlink_to(jar)
            except OSError:
                copyfile(jar, target)
        yield base if str(base).isascii() else _short_path(base)
