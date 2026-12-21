"""统一检查入口。默认检查相对 HEAD 的当前文件，包括尚未跟踪的文件。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

from checks.project import changes, project_files, revision
from checks.hook import checked_snapshot, remember_success
from checks.runner import check


def options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--changed", action="store_true", help="只查工作区差异")
    scope.add_argument("--all", action="store_true", help="检查整个项目")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--architecture", action="store_true", help="只查架构，默认全项目"
    )
    mode.add_argument(
        "--scan-only", action="store_true", help="结构与规模检查，不运行外部测试"
    )
    parser.add_argument("--base", default="HEAD", help="对照提交，默认 HEAD")
    parser.add_argument("--json", action="store_true", help="输出全部问题的 JSON")
    parser.add_argument("--show-known", action="store_true", help="展开存量问题")
    return parser.parse_args()


def main() -> int:
    if sys.argv[1:] == ["--hook"]:
        from checks.hook import main as hook

        return hook()
    args = options()
    try:
        base = revision(args.base)
        full = args.all or (args.architecture and not args.changed)
        paths = project_files() if full else changes(base)
        snapshot = (
            None
            if args.architecture or args.scan_only
            else checked_snapshot(paths, base)
        )
        report = check(
            paths,
            base,
            full=full,
            architecture=args.architecture,
            scan_only=args.scan_only,
        )
        if snapshot and report.passed:
            remember_success(snapshot)
        print(
            json.dumps(report.record(), ensure_ascii=False)
            if args.json
            else report.text(args.show_known)
        )
        return 0 if report.passed else 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        reason = f"检查未完成，{exc}"
        print(json.dumps({"ok": False, "error": reason}) if args.json else reason)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
