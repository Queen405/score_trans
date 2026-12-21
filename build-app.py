# AGPL-3.0-or-later · Queen405 · See ADDITIONAL_TERMS.md in the repository root (§7b–c).
"""Score Trans CI build script (backend + Audiveris + JRE staging).

Generates the complete ``build-resources/`` directory for CI electron-builder
packaging. Called only by GitHub Actions workflows; local packaging is not supported.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from score_trans.models.common.errors import ExternalToolError
from score_trans.models.settings.provider_profiles import (
    DEEPSEEK_API_BASE_URL,
    DEEPSEEK_FLASH_MODEL,
    DEEPSEEK_OFFICIAL_IDS,
)

PROJECT_ROOT = Path(__file__).resolve().parent
BUILD_RESOURCES = PROJECT_ROOT / "build-resources"
BACKEND_DIST = BUILD_RESOURCES / "backend"
THIRD_PARTY = BUILD_RESOURCES / "third_party"
JRE_DIR = THIRD_PARTY / "jre"
AUVERERIS_DIR = THIRD_PARTY / "audiveris"

# JDK 25 path (CI uses setup-java; SCORE_TRANS_JAVA_HOME takes priority)
LOCAL_JDK = Path(
    os.environ.get("SCORE_TRANS_JAVA_HOME")
    or os.environ.get("JAVA_HOME")
    or r"E:\ENV\JAVA\JDK25"
)
JAVA = "java.exe" if sys.platform == "win32" else "java"
JLINK = "jlink.exe" if sys.platform == "win32" else "jlink"

# jdeps --multi-release 25 --ignore-missing-deps --print-module-deps
#       --class-path '*' audiveris.jar   (run in the distribution's lib directory)
_AUDIVERIS_MODULES = (
    "java.base",
    "java.compiler",
    "java.desktop",
    "java.instrument",
    "java.management",
    "java.naming",
    "java.rmi",
    "java.scripting",
    "java.sql",
    "jdk.attach",
    "jdk.jdi",
    # Providers and reflective dependencies that static analysis can miss.
    "jdk.zipfs",  # Audiveris opens .omr books via the jar: filesystem.
    "jdk.charsets",
    "jdk.localedata",
    "jdk.crypto.ec",
    "jdk.unsupported",
    "jdk.management",
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def run(
    cmd: list[str], cwd: str | Path | None = None, env: dict | None = None, **kwargs
) -> None:
    """Run a command, streaming stdout/stderr, and raise on failure."""
    merged_env = {**os.environ, **(env or {})}
    print(f"\n>>> {' '.join(cmd)}")
    result = subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, env=merged_env, check=False, **kwargs
    )
    if result.returncode != 0:
        print(f"\n[ERROR] 命令失败 (exit {result.returncode}): {' '.join(cmd)}")
        sys.exit(1)


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------------------
# Published defaults validation
# ---------------------------------------------------------------------------

ENGINE_PUBLIC_KEY = os.getenv("SCORE_TRANS_ENGINE_PUBLIC_KEY", "").strip()
_PUBLISHED_DEFAULTS_SRC = (
    PROJECT_ROOT / "backend" / "score_trans" / "config" / "published_defaults.json"
)
_ENV_EXAMPLE_SRC = PROJECT_ROOT / "backend" / "score_trans" / "config" / "env.example"

_PRIVATE_NAME_FRAGMENTS = ("api_key", "token", "password", "secret", "credential")
_ABSOLUTE_PATH_RE = re.compile(
    r"^[A-Za-z]:[\\/]"  # Windows drive path (C:\ or C:/)
    r"|^/"  # Unix absolute path
    r"|^~"  # Home directory
    r"|/Users/"  # macOS user directory
    r"|\\\\",  # UNC path
)
_BACKEND_STRING_KEYS = (
    "audiveris_max_heap",
    "audiveris_max_pixel_count",
    "audiveris_scan_extra_candidates",
    "audiveris_step_timeout_seconds",
    "audiveris_auto_upscale",
    "audiveris_min_image_edge",
    "target_key",
    "accidental_mode",
    "measure_number_mode",
    "jianpu_syntax_highlight",
    "jianpu_content_scale_percent",
    "jianpu_system_gap_percent",
    "jianpu_short_note_gap_percent",
    "enable_omr_ocr",
    "output_dir",
)


def _parse_env_example(path: Path) -> dict[str, str]:
    """Parse env.example into a flat KEY -> value mapping.

    Strips surrounding single/double quotes so that JSON profile values
    can be re-parsed downstream.
    """
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        result[key] = value
    return result


def _reject_private_or_path_values(payload: object, trail: str = "") -> None:
    """Recursively reject private field names and absolute-path string values."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            lower = str(key).lower()
            if any(frag in lower for frag in _PRIVATE_NAME_FRAGMENTS):
                raise RuntimeError(
                    f"published_defaults.json contains private field: {trail}.{key}"
                )
            if isinstance(value, str) and _ABSOLUTE_PATH_RE.search(value):
                raise RuntimeError(
                    f"published_defaults.json contains an absolute path or "
                    f"user directory: {trail}.{key}={value!r}"
                )
            _reject_private_or_path_values(value, f"{trail}.{key}")
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            _reject_private_or_path_values(item, f"{trail}[{index}]")


def _validate_review_provider(section: dict, env_vars: dict[str, str]) -> None:
    """AI review uses the built-in profile, without a configurable provider list."""
    expected = {
        "provider": DEEPSEEK_OFFICIAL_IDS["ai"],
        "base_url": DEEPSEEK_API_BASE_URL,
        "model": DEEPSEEK_FLASH_MODEL,
    }
    for field, value in expected.items():
        if section.get(field) != value:
            raise RuntimeError(f"baseline providers.ai.{field} must be {value!r}")
        if field != "provider":
            name = f"SCORE_TRANS_AI_{field.upper()}"
            if env_vars.get(name) != value:
                raise RuntimeError(f"env.example {name} must be {value!r}")


def _cross_validate_providers(providers: dict, env_vars: dict[str, str]) -> None:
    """Ensure baseline provider selections match env.example profiles."""
    for kind in ("ocr", "ai", "assistant"):
        section = providers.get(kind)
        if not isinstance(section, dict):
            raise TypeError(
                f"published_defaults.json providers.{kind} must be an object"
            )
        if kind == "ai":
            _validate_review_provider(section, env_vars)
            continue
        kind_upper = kind.upper()
        provider_env = f"SCORE_TRANS_{kind_upper}_PROVIDER"
        profiles_env = f"SCORE_TRANS_{kind_upper}_PROVIDER_PROFILES"

        baseline_id = section.get("provider")
        env_provider_id = env_vars.get(provider_env, "")
        if not env_provider_id:
            raise RuntimeError(f"env.example is missing {provider_env}")
        if baseline_id != env_provider_id:
            raise RuntimeError(
                f"baseline providers.{kind}.provider={baseline_id!r} does not match "
                f"env.example {provider_env}={env_provider_id!r}"
            )

        profiles_raw = env_vars.get(profiles_env, "")
        if not profiles_raw:
            raise RuntimeError(f"env.example is missing {profiles_env}")
        try:
            profiles = json.loads(profiles_raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"env.example {profiles_env} is not valid JSON: {exc}"
            ) from exc
        if not isinstance(profiles, list) or not profiles:
            raise RuntimeError(
                f"env.example {profiles_env} must be a non-empty JSON array"
            )

        matched = None
        for profile in profiles:
            if isinstance(profile, dict) and profile.get("id") == baseline_id:
                matched = profile
                break
        if matched is None:
            raise RuntimeError(
                f"baseline providers.{kind}.provider={baseline_id!r} is not "
                f"present in env.example {profiles_env}"
            )

        baseline_url = section.get("base_url")
        if matched.get("base_url") != baseline_url:
            raise RuntimeError(
                f"baseline providers.{kind}.base_url={baseline_url!r} does not "
                f"match profile {baseline_id!r} base_url={matched.get('base_url')!r}"
            )
        baseline_model = section.get("model")
        if matched.get("model") != baseline_model:
            raise RuntimeError(
                f"baseline providers.{kind}.model={baseline_model!r} does not "
                f"match profile {baseline_id!r} model={matched.get('model')!r}"
            )
        if kind == "ocr":
            baseline_fallback = section.get("fallback_model", "")
            if matched.get("fallback_model", "") != baseline_fallback:
                raise RuntimeError(
                    f"baseline providers.ocr.fallback_model={baseline_fallback!r} "
                    f"does not match profile {baseline_id!r} "
                    f"fallback_model={matched.get('fallback_model')!r}"
                )


def _validate_published_defaults(project_root: Path) -> dict:
    """Validate published_defaults.json structure and cross-check providers."""
    path = (
        project_root / "backend" / "score_trans" / "config" / "published_defaults.json"
    )
    if not path.is_file():
        raise RuntimeError(f"published_defaults.json not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"published_defaults.json is invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise TypeError("published_defaults.json must be a JSON object")
    if payload.get("version") != 1:
        raise RuntimeError(
            f"published_defaults.json version must be 1, got {payload.get('version')!r}"
        )

    _reject_private_or_path_values(payload)

    backend = payload.get("backend")
    if not isinstance(backend, dict):
        raise TypeError("published_defaults.json must contain a 'backend' object")
    for key in _BACKEND_STRING_KEYS:
        if not isinstance(backend.get(key), str):
            raise TypeError(f"published_defaults.json backend.{key} must be a string")
    providers = payload.get("providers")
    if not isinstance(providers, dict):
        raise TypeError("published_defaults.json must contain a 'providers' object")

    env_example = project_root / "backend" / "score_trans" / "config" / "env.example"
    if not env_example.is_file():
        raise RuntimeError(f"env.example not found: {env_example}")
    env_vars = _parse_env_example(env_example)
    _cross_validate_providers(providers, env_vars)

    return payload


# ---------------------------------------------------------------------------
# Step 1 - Build Python backend (PyInstaller)
# ---------------------------------------------------------------------------


def build_backend() -> None:
    print("\n" + "=" * 60)
    print("[1/4] Build Python backend (PyInstaller) ...")
    print("=" * 60)

    # Fail fast: validate published_defaults.json before any expensive build step.
    _validate_published_defaults(PROJECT_ROOT)
    print("    published_defaults.json validated")

    python = sys.executable

    # Ensure PyInstaller is installed
    try:
        subprocess.run(
            [python, "-m", "PyInstaller", "--version"],
            capture_output=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise RuntimeError(
            "Install locked build dependencies with: uv sync --extra build --locked"
        ) from exc

    # Clean previous build (only PyInstaller's own output, not build-resources)
    for d in [
        PROJECT_ROOT / "build" / "pyinstaller",
        PROJECT_ROOT / "dist" / "backend",
    ]:
        if d.exists():
            shutil.rmtree(d)

    # Run PyInstaller
    run(
        [python, "-m", "PyInstaller", "pyinstaller.spec", "--noconfirm"],
        cwd=PROJECT_ROOT,
    )

    # Copy output to build-resources/backend (using copy2 to resolve symlinks)
    pyinstaller_out = PROJECT_ROOT / "dist" / "backend"
    if BACKEND_DIST.exists():
        shutil.rmtree(BACKEND_DIST)
    shutil.copytree(pyinstaller_out, BACKEND_DIST, copy_function=shutil.copy2)

    # Copy .env (env.example as default config) into the backend bundle
    env_example = PROJECT_ROOT / "backend" / "score_trans" / "config" / "env.example"
    env_target = BACKEND_DIST / ".env"
    if env_example.exists():
        shutil.copy2(env_example, env_target)
        if ENGINE_PUBLIC_KEY:
            if len(bytes.fromhex(ENGINE_PUBLIC_KEY)) != 32:
                raise ValueError("Invalid SCORE_TRANS_ENGINE_PUBLIC_KEY")
            with env_target.open("a", encoding="utf8") as f:
                f.write(f"\nSCORE_TRANS_ENGINE_PUBLIC_KEY={ENGINE_PUBLIC_KEY}\n")
        else:
            print(
                "WARNING: engine downloads disabled without SCORE_TRANS_ENGINE_PUBLIC_KEY"
            )
        print(f"    .env copied: {env_target}")

    # Copy published_defaults.json into the backend bundle
    defaults_src = _PUBLISHED_DEFAULTS_SRC
    defaults_target = BACKEND_DIST / "published_defaults.json"
    if defaults_src.exists():
        shutil.copy2(defaults_src, defaults_target)
        print(f"    published_defaults.json copied: {defaults_target}")

    exe = BACKEND_DIST / ("backend.exe" if sys.platform == "win32" else "backend")
    size_mb = exe.stat().st_size / (1024 * 1024) if exe.exists() else 0
    print(f"    backend built: {exe}  ({size_mb:.1f} MB)")


# ---------------------------------------------------------------------------
# Step 2 - Set up third_party/audiveris
# ---------------------------------------------------------------------------


def validate_java_toolchain() -> None:
    """Check the build JDK before starting PyInstaller or Gradle."""
    for binary in (JAVA, JLINK):
        path = LOCAL_JDK / "bin" / binary
        if not path.is_file():
            raise ExternalToolError(
                f"SCORE_TRANS_JAVA_HOME / JAVA_HOME must point to JDK 25. Missing {path}"
            )
    version = subprocess.run(
        [str(LOCAL_JDK / "bin" / JAVA), "-version"],
        capture_output=True,
        text=True,
        check=True,
    )
    if not re.search(r'version "25[.\"]', version.stderr + version.stdout):
        raise ExternalToolError(f"Expected JDK 25 at {LOCAL_JDK}: {version.stderr}")


def setup_audiveris() -> None:
    """Build a distribution with all runtime jars; never ship a Gradle project."""
    src = PROJECT_ROOT / "third_party" / "audiveris"
    wrapper = src / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
    if sys.platform != "win32":
        wrapper.chmod(wrapper.stat().st_mode | 0o111)
    env = {**os.environ, "JAVA_HOME": str(LOCAL_JDK)}
    subprocess.run(
        [str(wrapper), "clean", ":app:installDist", "--no-daemon", "--console=plain"],
        cwd=src,
        env=env,
        check=True,
    )
    distribution = src / "app" / "build" / "install" / "app"
    if not (distribution / "lib" / "audiveris.jar").is_file():
        raise RuntimeError(f"Audiveris distribution missing: {distribution}")
    if AUVERERIS_DIR.exists():
        shutil.rmtree(AUVERERIS_DIR)
    shutil.copytree(distribution, AUVERERIS_DIR)
    for notice in ("LICENSE", "LICENSE.txt", "NOTICE", "NOTICE.md"):
        if (src / notice).is_file():
            shutil.copy2(src / notice, AUVERERIS_DIR / notice)
    _assert_no_tesseract_artifacts(AUVERERIS_DIR)


def _tesseract_artifacts(audiveris_dir: Path) -> list[Path]:
    """Return paths that would ship Tesseract or its OCR data."""
    if not audiveris_dir.exists():
        return []
    artifacts: list[Path] = []
    for path in audiveris_dir.rglob("*"):
        name = path.name.casefold()
        if (
            "tesseract" in name
            or "leptonica" in name
            or name == "tessdata"
            or name.endswith(".traineddata")
        ):
            artifacts.append(path)
    return artifacts


def _assert_no_tesseract_artifacts(audiveris_dir: Path) -> None:
    artifacts = _tesseract_artifacts(audiveris_dir)
    if artifacts:
        rendered = ", ".join(str(path) for path in artifacts[:5])
        suffix = " ..." if len(artifacts) > 5 else ""
        raise RuntimeError(
            f"Audiveris package contains Tesseract artifacts: {rendered}{suffix}"
        )


# ---------------------------------------------------------------------------
# Step 3 - Link the Java runtime used by Audiveris
# ---------------------------------------------------------------------------


def build_java_runtime() -> None:
    """Link with the build JDK on each target OS, preserving the bundled Java path."""
    runtime = JRE_DIR / "jdk"
    if JRE_DIR.exists():
        shutil.rmtree(JRE_DIR)
    JRE_DIR.mkdir(parents=True)
    run(
        [
            str(LOCAL_JDK / "bin" / JLINK),
            "--add-modules",
            ",".join(_AUDIVERIS_MODULES),
            "--include-locales=en,zh",
            "--strip-debug",
            "--no-header-files",
            "--no-man-pages",
            # Compress the whole image in the installer. Per-class compression
            # increases our Windows NSIS ZIP payload by about 8 MiB.
            "--compress=zip-0",
            "--output",
            str(runtime),
        ]
    )
    # jlink generates legal/ for the linked modules. The vendor notice is separate.
    notice = LOCAL_JDK / "NOTICE"
    if notice.is_file():
        shutil.copy2(notice, runtime / "NOTICE")

    # Run the generated launcher to catch incomplete native dependencies as well.
    run([str(runtime / "bin" / JAVA), "--list-modules"])


def _purge_trash_leftovers() -> None:
    """Remove ``.trash-*/hs_err_pid*/replay_pid*`` the safe-rmtree shim stashes
    inside ``build-resources/``, so electron-builder does not bundle them."""
    if not BUILD_RESOURCES.exists():
        return
    targets = [
        entry
        for entry in BUILD_RESOURCES.rglob("*")
        if ".trash-" in entry.name
        or entry.name.startswith(("hs_err_pid", "replay_pid"))
    ]
    targets.sort(key=lambda e: len(e.parts), reverse=True)
    removed = 0
    for t in targets:
        if t.is_symlink():
            continue
        if t.is_dir():
            shutil.rmtree(t)
        else:
            t.unlink(missing_ok=True)
        removed += 1
    print(f"    Purged .trash/crash-log leftovers: {removed} items")


def _finalize_third_party() -> None:
    """Remove stale build artifacts before electron-builder packages resources."""
    _purge_trash_leftovers()
    old_gradle = THIRD_PARTY / "gradle_home"
    if old_gradle.exists():
        shutil.rmtree(old_gradle)


# ---------------------------------------------------------------------------
# Step 4 - Stage license / notice files
# ---------------------------------------------------------------------------

_ROOT_NOTICES = ("LICENSE", "NOTICE", "ADDITIONAL_TERMS.md", "THIRD_PARTY_NOTICES.md")
_REQUIRED_COMPLIANCE_FILES = (
    *_ROOT_NOTICES,
    "docs/licensing.md",
    "backend/LICENSE",
    "backend/NOTICE",
    "third_party/audiveris/LICENSE",
    "third_party/audiveris/MODIFICATIONS.md",
)


def _find_pymupdf_license() -> Path | None:
    """Locate the PyMuPDF COPYING file in the build environment."""
    from importlib.metadata import distribution

    try:
        dist = distribution("pymupdf")
    except Exception:
        return None
    for entry in dist.files or ():
        name = Path(entry).name.upper()
        if name.startswith(("COPYING", "LICENSE")) and ".dist-info" in str(entry):
            candidate = Path(dist.locate_file(entry))
            if candidate.is_file():
                return candidate
    return None


def stage_compliance_files() -> None:
    """Ship license and notice files next to the binaries they cover."""
    missing = [
        name
        for name in _REQUIRED_COMPLIANCE_FILES
        if not (PROJECT_ROOT / name).is_file()
    ]
    if missing:
        raise RuntimeError("Missing compliance files: " + ", ".join(missing))

    ensure_dir(BUILD_RESOURCES)
    for name in _ROOT_NOTICES:
        shutil.copy2(PROJECT_ROOT / name, BUILD_RESOURCES / name)
    shutil.copy2(
        PROJECT_ROOT / "docs" / "licensing.md",
        BUILD_RESOURCES / "LICENSING.md",
    )

    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(PROJECT_ROOT / "backend" / name, BACKEND_DIST / name)
    pymupdf_license = _find_pymupdf_license()
    if pymupdf_license is None:
        raise RuntimeError(
            "PyMuPDF COPYING not found; install the locked backend dependencies first"
        )
    shutil.copy2(pymupdf_license, BACKEND_DIST / "PyMuPDF-COPYING")

    shutil.copy2(
        PROJECT_ROOT / "third_party" / "audiveris" / "MODIFICATIONS.md",
        AUVERERIS_DIR / "MODIFICATIONS.md",
    )
    print(f"    compliance files staged in {BUILD_RESOURCES}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    from tools.release import validate

    validate()

    print("=" * 60)
    print("  Score Trans CI build (staging build-resources/)")
    print("=" * 60)
    print(f"Project root: {PROJECT_ROOT}")

    validate_java_toolchain()
    build_backend()
    setup_audiveris()
    build_java_runtime()
    _finalize_third_party()
    stage_compliance_files()

    print("\n" + "=" * 60)
    print("Build staging complete. CI runs electron-builder next.")
    print("=" * 60)


if __name__ == "__main__":
    main()
