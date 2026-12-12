"""历史记录只能抵扣同一位置、同一条规则已经存在的数量。"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
from typing import Literal

from .project import BASELINE, ROOT, blobs, source
from .rules import ERRORS, LIMITS, WARNINGS, Finding
from .scan import scan, sources

Ledger = dict[str, dict[str, int]]


def ledger(items: list[Finding]) -> Ledger:
    entries: Ledger = {}
    for item in items:
        entries.setdefault(item.path, {})[item.key] = item.value
    return entries


def parse_ledger(text: str) -> Ledger:
    data = json.loads(text)
    if data.get("version") != 1 or not isinstance(data.get("files"), dict):
        raise ValueError("存量记录格式错误")
    for path, entries in data["files"].items():
        if not source(path) or not isinstance(entries, dict):
            raise ValueError(f"无效存量文件 {path}")
        for key, value in entries.items():
            rule, sep, symbol = key.partition(" | ")
            if not (
                sep
                and symbol
                and rule in ERRORS | LIMITS | WARNINGS
                and rule != "PARSE"
                and type(value) is int
                and value > 0
            ):
                raise ValueError(f"无效存量记录 {path} {key}")
    return data["files"]


def read_ledger(base: str) -> Ledger:
    current = parse_ledger((ROOT / BASELINE).read_text(encoding="utf-8"))
    saved = blobs(base, {BASELINE}).get(BASELINE)
    if saved is not None:
        original = parse_ledger(saved)
        for path, entries in current.items():
            for key, value in entries.items():
                if value > original.get(path, {}).get(key, 0):
                    raise ValueError(f"禁止新增或放宽基线 {path} {key}")
    return current


@dataclass(frozen=True, slots=True)
class Result:
    finding: Finding
    previous: int
    status: Literal["known", "new", "worse"]

    @property
    def blocked(self) -> bool:
        return self.status != "known" and self.finding.level == "error"

    def record(self) -> dict:
        return {
            **asdict(self.finding),
            "status": self.status,
            "previous": self.previous,
            "level": self.finding.level,
            "message": self.finding.message,
            "blocked": self.blocked,
        }


def classify(items: list[Finding], known: Ledger, original: Ledger) -> list[Result]:
    results = []
    for item in items:
        # 即使静态清单尚未清理，已经从对照提交消失的问题也不能再次获得豁免。
        count = min(
            table.get(item.path, {}).get(item.key, 0) for table in (known, original)
        )
        if item.rule == "PARSE":
            count = 0
        status = "known" if item.value <= count else ("worse" if count else "new")
        results.append(Result(item, count, status))
    return results


def audit(
    paths: set[str], base: str, architecture: bool = False
) -> tuple[int, list[Result]]:
    known = read_ledger(base)
    current = sources(paths)
    before = blobs(base, current.keys() & known.keys())
    # 未改的文件只扫描一次。对改过的历史问题重新核对基准提交的数值。
    same = {p for p, text in before.items() if current[p] == text.replace("\r\n", "\n")}
    now, old = scan(current, {p: text for p, text in before.items() if p not in same})
    old.extend(item for item in now if item.path in same)
    if architecture:
        now = [item for item in now if item.rule not in LIMITS]
    return len(current), classify(now, known, ledger(old))


def summary(count: int, results: list[Result], show_known: bool = False) -> str:
    totals = Counter(
        "known" if row.status == "known" else row.finding.level for row in results
    )
    lines = [
        f"扫描 {count} 个源码文件，存量 {totals['known']}，新增或加重的阻断 {totals['error']}、"
        f"严重警告 {totals['high']}、一般警告 {totals['warning']}"
    ]
    # 优先输出阻断项，确保 Hook 的有限反馈里保留修复位置。
    for row in sorted(results, key=lambda r: (not r.blocked, r.status == "known")):
        item = row.finding
        if row.status == "known" and not show_known:
            continue
        label = "known" if row.status == "known" else item.level
        delta = f" ({row.previous} → {item.value})" if row.status == "worse" else ""
        lines.append(
            f"[{label}] {item.path}:{item.line} {item.key}  {item.message}{delta}"
        )
    return "\n".join(lines)
