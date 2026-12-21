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
        attention=[dict(shape="beam", weight=0.12, x=40, y=50)],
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
    assert item.attention[0].weight == 0.12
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


def test_copista_ink_and_inspection_paths(tmp_path: Path) -> None:
    from PIL import Image
    from third_party.copista.ink import BLUE, GREEN, PURPLE, render

    page = Image.new("L", (100, 70), 255)
    page.paste(0, (11, 30, 19, 37))
    page.paste(0, (18, 7, 19, 32))
    page.paste(0, (45, 9, 47, 52))
    page.paste(0, (60, 16, 64, 25))
    page.paste(0, (5, 55, 90, 57))
    page.putpixel((33, 61), 0)
    out = tmp_path / "final.png"
    marks = [
        (0, "measure", [0, 0, 99, 69], 1.0),
        (1, "note_quarter", [11, 30, 18, 36], 0.98),
        (2, "barLine_single", [44, 8, 48, 53], 0.85),
        (3, "accid_flat", [58, 14, 66, 27], 0.86),
        (4, "curve", [-1, 54, 102, 73], 0.92),
        (5, "flag", [100, 4, 110, 20], 0.8),
    ]
    mapped = {1: ""}
    inspections = render(page, marks, out, mapped)
    assert mapped[1] == "M11 30h8v7h-8Z"
    assert {m["shape"] for m in inspections} == {
        "barLine_single",
        "accid_flat",
        "curve",
    }
    assert all(m["hit_path"] for m in inspections)
    with Image.open(out) as layer:
        assert layer.getpixel((45, 11)) == BLUE
        assert layer.getpixel((60, 18)) == PURPLE
        assert layer.getpixel((18, 12)) == GREEN
        assert layer.getpixel((32, 55)) == GREEN
        assert layer.getpixel((33, 61))[3] == 0
        assert layer.getpixel((44, 11))[3] == 0


def test_copista_non_note_links_and_independent_deletion() -> None:
    from types import SimpleNamespace
    from third_party.copista.origins import bind
    from score_trans.domain.parse.musicxml import musicxml_to_scores
    from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
    from score_trans.models.provenance.schemas import SourceMap
    from score_trans.services.correct.entity_service import (
        copista_entities,
        entity_index,
    )
    from score_trans.services.correct.musicxml_patch import apply_deletions

    xml = """<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
    <direction origin="2"><direction-type><dynamics><f/></dynamics></direction-type></direction>
    <note id="st__n-s1-i1"><pitch><step>C</step><alter>1</alter><octave>4</octave></pitch>
    <duration>1</duration><type>quarter</type><accidental>sharp</accidental>
    <notations><articulations><staccato/></articulations></notations></note></measure></part></score-partwise>"""
    marks = [
        dict(
            inter_id=i,
            shape=name,
            grade=0.9,
            bounds=dict(x=5, y=6, width=8, height=9),
            hit_path="M5 6h8v9h-8Z",
        )
        for i, name in enumerate(["accid_sharp", "artic_stacc", "dynam_f", "beam"])
    ]
    items = [
        dict(id=1, staff=0, copied=False, origins=[("a", 0), ("mark", 1), ("beam", 3)])
    ]
    layout = SimpleNamespace(syms=[SimpleNamespace(staff=0)] * 4)
    linked, elements, inspections = bind(xml, items, marks, layout)
    assert inspections[0]["target_ids"] == ["s1:i1"]
    mapping = SourceMap(
        recognizer="copista",
        sheets=[
            dict(
                sheet_index=1,
                width=100,
                height=120,
                elements=elements,
                overlay_file="final.png",
            )
        ],
    )
    entities = entity_index(copista_entities(mapping))

    def roles(text: str) -> dict[str, str]:
        return {
            a.source_id: a.role
            for a in scores_to_jianpu_document(musicxml_to_scores(text)).anchors
        }

    expected = {
        "s1:i1": "note",
        "s1:i2": "accidental",
        "s1:i3": "articulation",
        "s1:i4": "dynamic",
    }
    assert roles(linked) == expected
    for key in entities:
        edited = apply_deletions(linked, [key], entities)
        assert roles(edited) == {k: v for k, v in expected.items() if k != key}
        assert "<pitch>" in edited


def test_copista_grace_and_trill_source_ranges() -> None:
    from score_trans.domain.parse.musicxml import musicxml_to_scores
    from score_trans.domain.write.jianpu_text import scores_to_jianpu_document

    xml = """<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
    <note id="st__n-s1-i1"><grace/><pitch><step>D</step><octave>4</octave></pitch><type>eighth</type></note>
    <note id="st__n-s1-i2__or-s1-i3"><pitch><step>C</step><octave>4</octave></pitch>
    <duration>1</duration><type>quarter</type>
    <notations><ornaments><trill-mark/></ornaments></notations></note></measure></part></score-partwise>"""
    doc = scores_to_jianpu_document(musicxml_to_scores(xml))
    tokens = {a.source_id: doc.text[a.start_utf16 : a.end_utf16] for a in doc.anchors}
    assert tokens == {"s1:i1": "2", "s1:i2": "1", "s1:i3": "^r"}


def test_copista_structural_marks_and_ambiguous_dots_stay_read_only() -> None:
    from types import SimpleNamespace
    from third_party.copista.origins import bind

    xml = """<score-partwise><part id="P1"><measure number="1">
    <note id="st__n-s1-i1"><dot/></note></measure></part></score-partwise>"""
    items = [dict(id=1, staff=0, copied=False, origins=[], box=[0, 0, 10, 10], dots=1)]
    shapes = ["barLine_single", "clef_G2", "flag", "tupletNum", "dots_1", "dots_1"]
    marks = [dict(inter_id=i, shape=name) for i, name in enumerate(shapes)]
    layout = SimpleNamespace(
        syms=[SimpleNamespace(staff=0, cx=13, cy=5)] * len(marks),
        staves=[SimpleNamespace(sp=10)],
    )
    _, linked, inspections = bind(xml, items, marks, layout)
    assert not linked
    assert len(inspections) == len(shapes)
    assert not any(
        "target_ids" in mark or "approximate" in mark for mark in inspections
    )
    _, linked, inspections = bind(xml, items, marks[:-1], layout)
    assert [e["shape"] for e in linked] == ["AUGMENTATION_DOT"]


def test_copista_candidates_preserve_recognized_ink(tmp_path: Path) -> None:
    from PIL import Image
    from third_party.copista.ink import ORANGE, GREEN, render

    page = Image.new("L", (80, 60), 255)
    page.paste(0, (10, 10, 18, 18))
    page.paste(0, (40, 10, 48, 18))
    marks = [(1, "note_quarter", [10, 10, 18, 18], 0.94)]
    candidates = [
        (2, "note_half", [10, 10, 18, 18], 0.02),
        (3, "note_half", [40, 10, 48, 18], 0.04),
    ]
    out = tmp_path / "overlay.png"
    result = render(page, marks, out, {1: ""}, candidates)
    assert len(result) == 1 and result[0]["low_confidence"]
    assert result[0]["source_id"] == "s1:weak3"
    with Image.open(out) as overlay:
        assert overlay.getpixel((13, 13)) == GREEN
        assert overlay.getpixel((43, 13)) == ORANGE


def test_old_copista_rejects_options_before_receiving_page(tmp_path: Path) -> None:
    import sys
    from score_trans.models.common.errors import ExternalToolError
    from score_trans.models.settings.config import ToolConfig
    from score_trans.services.recognize.copista import Worker

    script = """
import sys
from pathlib import Path
print('{"stage":"ready","settings":true}', flush=True)
for page in sys.stdin:
    with Path("jobs").open("a") as log:
        log.write(page)
    print('{"stage":"done"}', flush=True)
"""
    worker = Worker()
    args = [sys.executable, "-c", script]
    call = (args, tmp_path / "page.png", tmp_path, "test", None)
    config = ToolConfig(copista_candidates=True, copista_candidate_floor=2)
    try:
        worker.recognize(*call)
        with pytest.raises(ExternalToolError, match="候选阈值"):
            worker.recognize(*call, config=config)
        assert len((tmp_path / "jobs").read_text().splitlines()) == 1
    finally:
        worker.close()


def test_copista_sends_current_confidence_for_each_job(tmp_path: Path) -> None:
    import sys

    from score_trans.models.settings.config import ToolConfig
    from score_trans.services.recognize.copista import Worker

    script = """
import json
import sys
from pathlib import Path
print('{\"stage\":\"ready\",\"settings\":true}', flush=True)
for page in sys.stdin:
    Path('jobs').open('a').write(page)
    print('{\"stage\":\"done\"}', flush=True)
"""
    worker = Worker()
    args = [sys.executable, "-c", script]
    call = (args, tmp_path / "page.png", tmp_path, "test", None)
    try:
        worker.recognize(*call, config=ToolConfig(copista_confidence=5))
        worker.recognize(*call, config=ToolConfig(copista_confidence=17))
        jobs = [
            json.loads(line) for line in (tmp_path / "jobs").read_text().splitlines()
        ]
        assert [job["confidence"] for job in jobs] == [5, 17]
    finally:
        worker.close()


def test_engine_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path / "default"
    base.mkdir()
    monkeypatch.setattr(registry, "ENGINE_DIR", base)
    chosen = tmp_path / "自选目录"
    chosen.mkdir()
    other = chosen / "keep.txt"
    other.write_text("keep")
    root = chosen / "ScoreTrans-components"
    cpu, gpu = "copista-cpu", "copista-cuda"
    assert registry.manage(cpu, "directory", "relative").error
    assert registry.manage(cpu, "directory", str(chosen)).directories[cpu] == str(root)
    release = Release(version="1", components={"models": component("a")})
    src = base / ("a" * 64)
    src.mkdir()
    (src / "model").write_text("abc")
    registry.activate(gpu, release)
    with registry.acquire(gpu):
        assert registry.manage(cpu, "directory", "").error
    assert registry.manage(gpu, "directory", str(chosen)).error
    assert registry.directory(gpu) == base
    monkeypatch.setattr(registry, "check_release", lambda *_: None)
    assert not registry.manage(gpu, "directory", str(chosen)).error
    assert registry.parts(release, gpu)["models"] == root / src.name
    registry.activate(cpu, release)
    registry.manage(gpu, "remove")
    assert (root / src.name / "model").read_text() == "abc"
    assert not registry.manage(cpu, "directory", "").error
    assert registry.directory(cpu) == base
    assert other.read_text() == "keep"
    assert registry.status().installed == {cpu: "1"}
