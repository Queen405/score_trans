"""解析项目内相对导入、别名和路由函数体。无需加载 FastAPI 应用。"""

from __future__ import annotations

import ast
from importlib.util import resolve_name
from pathlib import PurePosixPath

from .python_metrics import Function, is_route, metrics
from .rules import Finding

ALLOWED = {
    "api": {"config", "exec", "models"},
    "exec": {"config", "models", "services", "utils"},
    "services": {"config", "dao", "domain", "models", "utils"},
    "dao": {"models", "utils"},
    "domain": {"models", "utils"},
    "models": set(),
    "utils": {"models"},
}
IO_MODULES = {
    "requests",
    "httpx",
    "aiohttp",
    "socket",
    "urllib.request",
    "http.client",
    "sqlite3",
    "subprocess",
    "shutil",
    "ftplib",
}
IO_CALLS = {
    "open",
    "builtins.open",
    "io.open",
    "zipfile.ZipFile",
    "os.open",
    "os.listdir",
    "os.scandir",
    "os.walk",
    "os.remove",
    "os.makedirs",
    "os.system",
    "os.popen",
}
FILE_METHODS = {
    "read_bytes",
    "read_text",
    "write_bytes",
    "write_text",
    "open",
    "mkdir",
    "iterdir",
    "glob",
    "rglob",
    "unlink",
    "exists",
    "is_file",
    "is_dir",
}


def name_of(expr: ast.expr) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return f"{name_of(expr.value)}.{expr.attr}"
    return ""


class Inspector(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        parts = PurePosixPath(path).parts
        self.layer = parts[2]
        self.package = ".".join(parts[1:-1])
        self.scopes: list[str] = []
        self.in_route = False
        self.aliases: dict[str, str] = {}
        self.findings: list[Finding] = []

    def emit(self, node: ast.AST, rule: str, detail: str = "", value: int = 1) -> None:
        self.findings.append(
            Finding(
                self.path,
                node.lineno,
                ".".join(self.scopes) or "<module>",
                rule,
                detail,
                value,
            )
        )

    def check_import(self, node: ast.AST, target: str) -> None:
        top, _, rest = target.partition(".")
        if top == "score_trans" and self.layer in ALLOWED:
            layer = rest.partition(".")[0]
            if layer and layer != self.layer and layer not in ALLOWED[self.layer]:
                self.emit(node, "PY-LAYER", f"{self.layer} → {layer}")
        if top in {"fastapi", "starlette"} and self.layer != "api":
            self.emit(node, "PY-HTTP", target)
        if self.layer == "domain" and any(
            target == m or target.startswith(m + ".") for m in IO_MODULES
        ):
            self.emit(node, "PY-IO", target)
        if top == "sqlite3" and self.layer not in {"dao", "domain"}:
            self.emit(node, "PY-SQL", target)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self.aliases[alias.asname] = alias.name
            self.check_import(node, alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        try:
            base = resolve_name("." * node.level + (node.module or ""), self.package)
        except ImportError:
            self.emit(node, "PARSE", "相对导入超出包根目录")
            return
        for alias in node.names:
            self.aliases[alias.asname or alias.name] = f"{base}.{alias.name}"
        if base == "score_trans":
            for alias in node.names:
                self.check_import(node, f"{base}.{alias.name}")
        else:
            self.check_import(node, base)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scopes.append(node.name)
        self.generic_visit(node)
        self.scopes.pop()

    def visit_FunctionDef(self, node: Function) -> None:
        self.scopes.append(node.name)
        previous = self.in_route
        self.in_route = self.layer == "api" and is_route(node)
        for rule, value in metrics(node, self.in_route):
            self.emit(node, rule, value=value)
        if self.in_route and any(
            isinstance(n, (ast.If, ast.For, ast.While, ast.Match)) for n in node.body
        ):
            self.emit(node, "PY-FLOW")
        self.generic_visit(node)
        self.in_route = previous
        self.scopes.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if self.layer in {"models", "domain", "dao"} and isinstance(
            node.value, ast.Name
        ):
            name = self.aliases.get(node.value.id, node.value.id)
            if name == "os" and node.attr in {"getenv", "environ"}:
                self.emit(node, "PY-ENV", f"os.{node.attr}")
        if (
            self.layer == "exec"
            and node.attr == "state"
            and name_of(node.value).endswith("app")
        ):
            self.emit(node, "PY-STATE")
        if self.in_route and node.attr.endswith(("_lock", "_limiter")):
            self.emit(node, "PY-ROUTE", node.attr)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if self.layer not in {"models", "domain", "dao"} or not isinstance(
            node.ctx, ast.Load
        ):
            return
        target = self.aliases.get(node.id)
        if target in {"os.environ", "os.getenv"}:
            self.emit(node, "PY-ENV", target)

    def visit_Constant(self, node: ast.Constant) -> None:
        if self.layer in {"exec", "services"} and isinstance(node.value, str):
            if node.value.startswith(("data: ", "event: ", ": keep-alive")):
                self.emit(node, "PY-SSE")

    def visit_Call(self, node: ast.Call) -> None:
        base, dot, tail = name_of(node.func).partition(".")
        target = self.aliases.get(base, base) + dot + tail
        method = target.rsplit(".", 1)[-1]
        if self.layer == "domain" and (target in IO_CALLS or method in FILE_METHODS):
            self.emit(node, "PY-IO", target)
        if self.in_route and method in {
            "Lock",
            "Semaphore",
            "set_limit",
            "create_task",
            "cache_maintenance",
            "acquire",
            "release",
        }:
            self.emit(node, "PY-ROUTE", method)
        if self.layer != "dao" and method in {
            "execute",
            "executemany",
            "executescript",
        }:
            query = node.args[0] if node.args else None
            if isinstance(query, ast.Constant) and isinstance(query.value, str):
                if (
                    query.value.strip()
                    .upper()
                    .startswith(("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE "))
                ):
                    self.emit(node, "PY-SQL", method)
        self.generic_visit(node)


def inspect(path: str, source: str) -> list[Finding]:
    visitor = Inspector(path)
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        return [Finding(path, exc.lineno or 1, "<module>", "PARSE", exc.msg)]
    visitor.visit(tree)
    visitor.findings.append(
        Finding(path, 1, "<module>", "FILE", value=len(source.splitlines()))
    )
    return visitor.findings
