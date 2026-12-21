"""只在需要时启动一次 Node，批量分析工作区和基准版本的源码。"""

from __future__ import annotations

import json
import subprocess

from . import backend
from .project import ROOT, available, source
from .rules import Finding, consolidate


def sources(paths: set[str]) -> dict[str, str]:
    return {
        p: (ROOT / p).read_text(encoding="utf-8-sig")
        for p in sorted(paths)
        if source(p) and available(p)
    }


def scan(*versions: dict[str, str]) -> list[list[Finding]]:
    findings = [[] for _ in versions]
    scripts = [{} for _ in versions]
    for i, files in enumerate(versions):
        for path, text in files.items():
            if path.endswith(".py"):
                findings[i].extend(backend.inspect(path, text))
            else:
                scripts[i][path] = text
    if any(scripts):
        response = subprocess.run(
            ["node", "tools/checks/frontend.mjs"],
            cwd=ROOT,
            check=True,
            input=json.dumps(scripts, ensure_ascii=False).encode(),
            stdout=subprocess.PIPE,
            timeout=60,
        )
        for rows, js in zip(findings, json.loads(response.stdout), strict=True):
            rows.extend(Finding(**row) for row in js)
    return [consolidate(items) for items in findings]
