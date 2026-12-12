"""规范检查器的回归用例。合成违规源码只在内存和隔离目录中使用。"""

from __future__ import annotations

import pytest

from tools.checks.backend import inspect
from tools.checks.rules import consolidate


@pytest.mark.parametrize(
    ("file", "code", "rule"),
    [
        ("api/foo/routes.py", "from ...services import files", "PY-LAYER"),
        ("exec/foo/actions.py", "from score_trans import domain", "PY-LAYER"),
        ("exec/jobs.py", "from fastapi.responses import Response", "PY-HTTP"),
        ("models/page.py", "import score_trans.config as cfg", "PY-LAYER"),
        ("domain/io.py", "from pathlib import Path\nPath('a').read_bytes()", "PY-IO"),
        ("domain/io.py", "import requests as net", "PY-IO"),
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
