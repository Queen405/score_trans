"""按会话记录本轮开始时的文件指纹，Stop 时只核对本轮实际变化。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from .project import ROOT, changes, fingerprints, revision, scratch
from .runner import check

THREAD = os.getenv("CODEX_THREAD_ID", "")


def state_path(session: str) -> Path:
    key = hashlib.sha256(f"{ROOT}\0{session}".encode()).hexdigest()
    return scratch("codex-checks") / f"{key}.json"


def save(path: Path, state: dict) -> None:
    with NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8"
    ) as out:
        json.dump(state, out)
    Path(out.name).replace(path)


def checked_snapshot(paths: set[str], base: str) -> tuple[str, dict] | None:
    """手动检查覆盖了本轮全部改动时，Stop 可复用同一份结果。"""
    if not THREAD or not state_path(THREAD).exists():
        return None
    state = json.loads(state_path(THREAD).read_text(encoding="utf-8"))
    if state.get("base") != base or not state.get("turn") or "start" not in state:
        return None
    now = fingerprints()
    if not difference(state["start"], now) <= paths:
        return None
    return state["turn"], now


def remember_success(snapshot: tuple[str, dict]) -> None:
    turn, checked = snapshot
    path = state_path(THREAD)
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("turn") == turn and fingerprints() == checked:
        save(path, {**state, "passed": checked})


def difference(before: dict[str, str], now: dict[str, str]) -> set[str]:
    return {p for p in now.keys() | before.keys() if now.get(p) != before.get(p)}


def feedback(message: str, retried: bool) -> dict:
    if retried:
        return {"systemMessage": "规范检查仍未通过，已停止自动重试。\n" + message}
    return {
        "decision": "block",
        "reason": (
            "项目检查未通过。仅修复本任务引入的问题，保留他人的修改。"
            "不得放宽规则、扩大基线或删除测试。无法解决时如实报告。\n" + message
        ),
    }


def stop(event: dict, path: Path, state: dict) -> dict:
    now = fingerprints()
    before = state.get("start")
    base = state.get("base") or revision()
    if before is None:
        # 首次启用时本轮可能没有收到开始事件。此时只能使用工作区差异。
        touched = changes(base)
    else:
        touched = difference(before, now)
    if not touched:
        return {}

    # 仅在同一轮、同一组文件和相同项目内容下复用成功结果。
    if state.get("passed") == now:
        return {}
    retried = bool(event.get("stop_hook_active") or state.get("retried"))
    state["retried"] = True
    save(path, state)
    report = check(touched, base)
    if not report.passed:
        message = report.text()[:4200]
        if before is None:
            message = "未找到本轮初始快照，请先辨别已有改动。\n" + message
        return feedback(message, retried)
    state["passed"] = now
    save(path, state)
    if any(r.status != "known" for r in report.results):
        return {"systemMessage": report.text()[:2400]}
    return {}


def handle(event: dict) -> dict:
    session = event.get("session_id")
    if not session:
        raise ValueError("缺少 session_id")
    path = state_path(session)
    if event.get("hook_event_name") == "UserPromptSubmit":
        save(
            path,
            {"base": revision(), "start": fingerprints(), "turn": event.get("turn_id")},
        )
        return {}
    if event.get("hook_event_name") != "Stop":
        return {}
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if (
        event.get("turn_id")
        and event["turn_id"] != state.get("turn")
        and not event.get("stop_hook_active")
    ):
        state = {}
    return stop(event, path, state)


def main() -> int:
    event = {}
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        result = handle(event)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        message = f"未能完成项目检查，{exc}"
        result = (
            feedback(message, bool(event.get("stop_hook_active")))
            if event.get("hook_event_name") == "Stop"
            else {"systemMessage": message}
        )
    # stdout 专用于钩子协议。ASCII 转义避免 Windows 子进程改变消息编码。
    print(json.dumps(result))
    return 0
