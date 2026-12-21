"""规范检查器的回归用例。合成违规源码只在内存和隔离目录中使用。"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from tools.checks import hook, project, report
from tools.checks.backend import inspect
from tools.checks.rules import Finding, consolidate
from tools.checks.runner import Report
from tools.checks.validation import commands


@pytest.mark.parametrize(
    ("file", "code", "rule"),
    [
        ("api/foo/routes.py", "from ...services import files", "PY-LAYER"),
        ("exec/foo/actions.py", "from score_trans import domain", "PY-LAYER"),
        ("exec/jobs.py", "from fastapi.responses import Response", "PY-HTTP"),
        ("models/page.py", "import score_trans.config as cfg", "PY-LAYER"),
        ("domain/io.py", "from pathlib import Path\nPath('a').read_bytes()", "PY-IO"),
        ("domain/io.py", "import requests as net", "PY-IO"),
        (
            "models/paths.py",
            "import os as env\nvalue = env.getenv('DATA_DIR')",
            "PY-ENV",
        ),
        (
            "domain/notes.py",
            "from os import environ as env\nvalue = env['KEY']",
            "PY-ENV",
        ),
        ("dao/paths.py", "import os\nvalue = os.environ.get('DATA_DIR')", "PY-ENV"),
        ("domain/io.py", "from zipfile import ZipFile as Z\nZ('a')", "PY-IO"),
        ("services/history.py", "db.execute('SELECT 1')", "PY-SQL"),
        ("services/tasks.py", "yield 'data: ' + payload", "PY-SSE"),
        ("dao/history.py", "from ..services import HistoryService", "PY-LAYER"),
        ("api/route.py", "async def broken(", "PARSE"),
    ],
)
def test_architecture_violation(file: str, code: str, rule: str) -> None:
    rows = inspect("backend/score_trans/" + file, code)
    assert rule in {r.rule for r in rows}


def test_route_transport_is_allowed_but_limiter_is_not() -> None:
    code = """
@router.get('/x')
async def fetch_data(req: Request, actions: Actions) -> Result:
    return await asyncio.to_thread(actions.load, req)
"""
    path = "backend/score_trans/api/items/routes.py"
    assert not consolidate(inspect(path, code))
    bad = code.replace("return await", "await limiter.set_limit(3)\n    return await")
    (issue,) = consolidate(inspect(path, bad))
    assert (issue.rule, issue.line, issue.symbol) == ("PY-ROUTE", 4, "fetch_data")


def test_nested_code_does_not_inflate_enclosing_complexity() -> None:
    code = """
def alpha() -> None:
    def beta(a: int) -> bool:
        if a and a > 2:
            return True
        return False
"""
    rows = inspect("backend/score_trans/domain/music.py", code)
    assert {f.symbol: f.value for f in rows if f.rule == "COMPLEX"} == {
        "alpha": 1,
        "alpha.beta": 3,
    }


def test_old_issue_never_grants_a_file_wide_exception() -> None:
    path = "backend/score_trans/api/pages.py"
    first = Finding(path, 2, "save", "PY-ROUTE", "set_limit")
    shifted = Finding(path, 23, "save", "PY-ROUTE", "set_limit")
    new = Finding(path, 25, "rename", "PY-ROUTE", "set_limit")
    known = report.ledger([first])
    assert not report.classify([shifted], known, known)[0].blocked
    assert report.classify([new], known, known)[0].blocked
    assert report.classify([first], known, {})[0].blocked
    repeated = report.classify(consolidate([first, shifted]), known, known)[0]
    assert repeated.blocked and repeated.status == "worse"


def test_baseline_cannot_be_enlarged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "ROOT", tmp_path)
    monkeypatch.setattr(
        report, "blobs", lambda *_: {project.BASELINE: '{"version":1,"files":{}}'}
    )
    path = tmp_path / project.BASELINE
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "files": {
                    "backend/score_trans/api/pages.py": {
                        "PY-ROUTE | save | set_limit": 1
                    }
                },
            }
        )
    )
    with pytest.raises(ValueError, match="放宽"):
        report.read_ledger("HEAD")


def test_generated_contract_is_verified_not_linted_as_handwritten_code(
    tmp_path: Path,
) -> None:
    assert not project.source(project.OPENAPI)
    steps = list(commands({project.OPENAPI}, False, tmp_path))
    assert any("check:api-types" in args for _, args in steps)


def test_git_scope_contains_staged_untracked_and_deleted_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project, "ROOT", tmp_path)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    for name in ["one.py", "two.py", "three.py"]:
        (tmp_path / name).write_text("x = 1")
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "fixture",
    )
    base = project.revision()
    (tmp_path / "one.py").write_text("x = 2")
    git("add", "one.py")
    (tmp_path / "two.py").unlink()
    (tmp_path / "新 文件.ts").write_text("const x = 1")
    (tmp_path / "three.py").write_text("x = 3")
    assert project.changes(base) == {"one.py", "two.py", "新 文件.ts", "three.py"}
    assert project.blobs(base, {"one.py", "新 文件.ts"}) == {"one.py": "x = 1"}
    assert not project.source("third_party/vendor/code.py")


def test_hook_checks_only_turn_changes_and_caps_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / "state.json"
    files = {"existing.py": "old"}
    monkeypatch.setattr(hook, "state_path", lambda _: state)
    monkeypatch.setattr(hook, "revision", lambda: "abc")
    monkeypatch.setattr(hook, "fingerprints", lambda: files.copy())
    calls = []

    def run(paths: set[str], base: str) -> Report:
        calls.append((paths, base))
        return Report(1, [], [{"command": "test", "ok": False, "output": "failure"}])

    monkeypatch.setattr(hook, "check", run)
    event = {"session_id": "one", "turn_id": "t", "hook_event_name": "UserPromptSubmit"}
    assert hook.handle({**event, "prompt": "sensitive"}) == {}
    assert "sensitive" not in state.read_text()
    event["hook_event_name"] = "Stop"
    assert hook.handle(event) == {}
    files["new.py"] = "new"
    assert hook.handle(event)["decision"] == "block"
    assert "decision" not in hook.handle({**event, "stop_hook_active": True})
    assert calls == [({"new.py"}, "abc")] * 2


def test_success_cache_is_invalidated_by_source_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / "state.json"
    now = {"a.py": "new"}
    monkeypatch.setattr(hook, "fingerprints", lambda: now.copy())
    calls = []

    def validate(files: set[str], base: str) -> Report:
        calls.append(files)
        return Report(1, [], [])

    monkeypatch.setattr(hook, "check", validate)
    hook.save(state, {"base": "abc", "start": {}})
    for content in ["new", "new", "other"]:
        now["a.py"] = content
        assert hook.stop({}, state, json.loads(state.read_text())) == {}
    assert len(calls) == 2


def test_manual_pass_requires_unchanged_turn_and_complete_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = tmp_path / "state.json"
    files = {"one.ts": "edited", "two.py": "added"}
    monkeypatch.setattr(hook, "THREAD", "example")
    monkeypatch.setattr(hook, "state_path", lambda _: state)
    monkeypatch.setattr(hook, "fingerprints", lambda: files.copy())
    hook.save(state, {"start": {"one.ts": "old"}, "base": "abc", "turn": "turn-1"})
    assert hook.checked_snapshot({"one.ts"}, "abc") is None
    assert hook.checked_snapshot(set(files), "other") is None
    check = hook.checked_snapshot(set(files), "abc")
    assert check
    files["one.ts"] = "changed during tests"
    hook.remember_success(check)
    assert "passed" not in json.loads(state.read_text())
    check = hook.checked_snapshot(set(files), "abc")
    assert check
    hook.remember_success(check)
    assert json.loads(state.read_text())["passed"] == files
