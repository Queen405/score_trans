from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "upgrade_fixture", Path(__file__).parents[1] / "tools/upgrade_fixture.py"
)
assert _SPEC and _SPEC.loader
fixture = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fixture)


def fake_release_download(
    monkeypatch: pytest.MonkeyPatch,
    *,
    asset_name: str,
    checksum_name: str,
    payload: bytes = b"previous installer",
    checksum_payload: bytes | None = None,
) -> None:
    checksum_payload = payload if checksum_payload is None else checksum_payload

    def list_releases(*args: object, **kwargs: object) -> bytes:
        return json.dumps([{"tagName": "v1.2.0"}, {"tagName": "v1.2.1"}]).encode()

    def download(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        directory = Path(args[args.index("-D") + 1])
        (directory / asset_name).write_bytes(payload)
        digest = hashlib.sha256(checksum_payload).hexdigest()
        (directory / "SHA256SUMS.txt").write_text(
            f"{digest}  {checksum_name}\n",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(fixture.subprocess, "check_output", list_releases)
    monkeypatch.setattr(fixture.subprocess, "run", download)


@pytest.mark.parametrize(
    "extension,canonical,sanitized",
    [
        ("exe", "Score Trans Setup 1.2.1.exe", "Score.Trans.Setup.1.2.1.exe"),
        ("dmg", "Score Trans-1.2.1-arm64.dmg", "Score.Trans-1.2.1-arm64.dmg"),
    ],
)
def test_previous_accepts_github_sanitized_installer_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    extension: str,
    canonical: str,
    sanitized: str,
) -> None:
    fake_release_download(monkeypatch, asset_name=sanitized, checksum_name=canonical)
    asset = fixture.previous(tmp_path / "previous", extension)
    assert asset == tmp_path / "previous" / sanitized
    assert (asset.parent / "version").read_text(encoding="utf-8") == "1.2.1"


def test_previous_rejects_previous_installer_checksum_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_release_download(
        monkeypatch,
        asset_name="Score.Trans.Setup.1.2.1.exe",
        checksum_name="Score Trans Setup 1.2.1.exe",
        checksum_payload=b"different installer",
    )
    with pytest.raises(RuntimeError, match="Previous installer checksum mismatch"):
        fixture.previous(tmp_path / "previous", "exe")
