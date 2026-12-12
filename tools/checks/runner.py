"""命令行与 Codex 钩子共有的检查流程。"""

from __future__ import annotations

from dataclasses import dataclass

from .report import Result, audit, summary
from .validation import validate


@dataclass(slots=True)
class Report:
    count: int
    results: list[Result]
    steps: list[dict]

    @property
    def passed(self) -> bool:
        return not any(x.blocked for x in self.results) and all(
            s["ok"] for s in self.steps
        )

    def text(self, show_known: bool = False) -> str:
        lines = [summary(self.count, self.results, show_known)]
        for step in self.steps:
            lines.append(f"[{'PASS' if step['ok'] else 'FAIL'}] {step['command']}")
            if step["output"]:
                lines.append(step["output"])
        return "\n".join(lines)

    def record(self) -> dict:
        return {
            "ok": self.passed,
            "scanned": self.count,
            "findings": [r.record() for r in self.results],
            "steps": self.steps,
        }


def check(
    paths: set[str],
    base: str,
    *,
    full: bool = False,
    architecture: bool = False,
    scan_only: bool = False,
) -> Report:
    count, results = audit(paths, base, architecture)
    steps = []
    if not (architecture or scan_only or any(x.blocked for x in results)):
        steps = validate(paths, full)
    return Report(count, results, steps)
