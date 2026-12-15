from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from score_trans.models.engines import Component, Engines, Release
from score_trans.services.engines import packages, registry


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for module in (packages, registry):
        monkeypatch.setattr(module, "ENGINE_DIR", tmp_path)
    monkeypatch.setattr(packages, "DOWNLOADS", tmp_path / "downloads")
    monkeypatch.setattr(registry, "ACTIVE", tmp_path / "installed.json")
    monkeypatch.setattr(registry, "DEFAULT", tmp_path / "default.txt")
    monkeypatch.setattr(registry, "STATE", Engines())
    monkeypatch.setattr(registry, "USERS", {})


def component(letter: str) -> Component:
    return Component(sha256=letter * 64, size=3, expanded=3)


def test_signed_catalog() -> None:
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes_raw().hex()
    payload = json.dumps({"protocol": 1, "platforms": {}})
    envelope = dict(payload=payload, signature=key.sign(payload.encode()).hex())
    assert packages.verify(json.dumps(envelope).encode(), pub).protocol == 1
    envelope["payload"] += " "
    with pytest.raises(ValueError, match="签名"):
        packages.verify(json.dumps(envelope).encode(), pub)


def test_bad_component(tmp_path: Path) -> None:
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("../other", "bad")
    with pytest.raises(ValueError, match="路径"):
        packages.extract(path, tmp_path / "stage", 3, lambda _: None)
    packages.DOWNLOADS.mkdir()
    partial = packages.DOWNLOADS / ("a" * 64 + ".part")
    partial.write_bytes(b"bad")
    with pytest.raises(ValueError, match="校验"):
        packages.download(component("a"), lambda _: None)
    assert not partial.exists()


def test_repair_and_reuse(tmp_path: Path) -> None:
    packages.DOWNLOADS.mkdir()
    path = tmp_path / "test.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("model", "abc")
    data = path.read_bytes()
    c = Component(sha256=hashlib.sha256(data).hexdigest(), size=len(data), expanded=3)
    partial = packages.DOWNLOADS / (c.sha256 + ".part")
    for _ in range(2):
        partial.write_bytes(data)
        dest = packages.install_component(c, lambda _: None)
        assert packages.install_component(c, lambda _: None) == dest
        assert (dest / "model").read_bytes() == b"abc"
        (dest / "model").write_bytes(b"xyz")


def test_shared_components(tmp_path: Path) -> None:
    assert registry.default_engine() == "audiveris"
    for name in ("a", "b", "c"):
        (tmp_path / (name * 64)).mkdir()
    for engine, name in [("copista-cpu", "b"), ("copista-cuda", "c")]:
        registry.activate(
            engine,
            Release(
                version="1",
                components={"models": component("a"), "ort": component(name)},
            ),
        )
    with registry.acquire("copista-cpu"):
        assert "使用中" in registry.manage("copista-cpu", "remove").error
    assert registry.manage("copista-cpu", "remove").installed == {"copista-cuda": "1"}
    assert not (tmp_path / ("b" * 64)).exists()
    assert (tmp_path / ("a" * 64)).exists()
    registry.manage("copista-cuda", "remove")
    assert not (tmp_path / ("a" * 64)).exists()


def test_failed_gpu_upgrade_keeps_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ("a" * 64)).mkdir()
    release = Release(version="1", components={"models": component("a")})
    registry.activate("copista-cuda", release)
    monkeypatch.setattr(registry, "install_component", lambda *_: None)
    registry.STATE.available = {
        "copista-cuda": release.model_copy(update={"version": "2"})
    }
    state = registry.manage("copista-cuda", "install")
    assert "设备不匹配" in state.error
    assert state.installed == {"copista-cuda": "1"}


def test_cancel_install_keeps_previous_state(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(*args: object) -> None:
        registry.manage("copista-cpu", "cancel")

    monkeypatch.setattr(registry, "install_component", interrupt)
    registry.STATE.available = {
        "copista-cpu": Release(version="2", components={"core": component("a")})
    }
    state = registry.manage("copista-cpu", "install")
    assert "取消" in state.error
    assert not state.installed and not state.busy
    registry.CANCEL.clear()


def test_copista_entities_without_omr(tmp_path: Path) -> None:
    from score_trans.exec.correct.actions import CorrectActions

    mapping = tmp_path / "score-link-map.json"
    entity = dict(
        source_id="s1:i1",
        inter_id=1,
        shape="NOTEHEAD_VOID",
        grade=0.998,
        bounds=dict(x=317, y=306, width=19, height=16),
        hit_path="M317 306Z",
        musicxml_locator=dict(contains="n-s1-i1"),
    )
    sheet = dict(
        sheet_index=1,
        width=1000,
        height=1400,
        overlay_file="final.png",
        elements=[entity],
        inspections=[
            dict(
                source_id="s1:mark2",
                inter_id=2,
                shape="beam",
                grade=0.88,
                bounds=entity["bounds"],
                hit_path="M317 306h8v1h-8Z",
            )
        ],
    )
    mapping.write_text(
        json.dumps(dict(version=3, recognizer="copista", sheets=[sheet]))
    )

    class Files:
        def get_path(self, key: str) -> Path:
            assert key == "source-map"
            return mapping

    result = CorrectActions(uploads=Files()).get_entities("", "source-map")
    item = result.sheets[0].entities[0]
    assert (item.source_id, item.current_score_kind, item.grade) == (
        "s1:i1",
        "onnx",
        0.998,
    )
    from score_trans.models.correct.schemas import CorrectionRequest

    mark = result.sheets[0].entities[1]
    assert mark.tag == "inspection" and mark.grade == 0.88
    assert mark.musicxml_locator is None and not mark.candidates and mark.hit_path
    for delete in (True, False):
        req = CorrectionRequest(
            original_musicxml="<score-partwise/>",
            omr_file_id="",
            source_map_file_id="source-map",
            deleted_source_ids=[mark.source_id] if delete else [],
            candidate_selections={} if delete else {mark.source_id: "NOTEHEAD_VOID"},
        )
        with pytest.raises(ValueError, match="仅供查看"):
            CorrectActions(uploads=Files()).apply_corrections(req)
