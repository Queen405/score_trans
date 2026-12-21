from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "smoke_package", Path(__file__).parents[1] / "tools/smoke_package.py"
)
assert _SPEC and _SPEC.loader
smoke = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(smoke)


def test_mac_checks_app_markers_and_framework_language_packs(tmp_path: Path) -> None:
    contents = tmp_path / "Score Trans.app/Contents"
    app = contents / "Resources"
    framework = (
        contents / "Frameworks/Electron Framework.framework/Versions/A/Resources"
    )
    for locale in ("en", "zh_CN"):
        (app / f"{locale}.lproj").mkdir(parents=True)
        directory = framework / f"{locale}.lproj"
        directory.mkdir(parents=True)
        (directory / "locale.pak").write_bytes(b"pack")
    smoke.validate_electron_locales(app, "darwin")

    extra = framework / "fr.lproj"
    extra.mkdir()
    with pytest.raises(ValueError, match="Unexpected Electron locales"):
        smoke.validate_electron_locales(app, "darwin")
    extra.rmdir()
    chinese = framework / "zh_CN.lproj/locale.pak"
    chinese.write_bytes(b"")
    with pytest.raises(ValueError, match="empty.*zh_CN"):
        smoke.validate_electron_locales(app, "darwin")
    chinese.unlink()
    with pytest.raises(ValueError, match="Missing.*zh_CN"):
        smoke.validate_electron_locales(app, "darwin")
    (app / "en.lproj").rmdir()
    with pytest.raises(ValueError, match="macOS app locales"):
        smoke.validate_electron_locales(app, "darwin")


def test_windows_requires_exact_nonempty_language_packs(tmp_path: Path) -> None:
    resources = tmp_path / "resources"
    locales = tmp_path / "locales"
    locales.mkdir()
    for name in ("en-US.pak", "zh-CN.pak"):
        (locales / name).write_bytes(b"pack")
    smoke.validate_electron_locales(resources, "win32")
    (locales / "zh-CN.pak").write_bytes(b"")
    with pytest.raises(ValueError, match="empty.*zh-CN"):
        smoke.validate_electron_locales(resources, "win32")
    (locales / "fr.pak").touch()
    with pytest.raises(ValueError, match="Unexpected Electron locales"):
        smoke.validate_electron_locales(resources, "win32")
