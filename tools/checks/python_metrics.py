"""函数统计止于嵌套函数的边界，路由只计执行体，不计签名和文档。"""

from __future__ import annotations

import ast
from collections.abc import Iterator

Function = ast.FunctionDef | ast.AsyncFunctionDef
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
CONTROLS = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.TryStar,
    ast.Match,
    ast.IfExp,
)


def is_route(node: Function) -> bool:
    return any(
        isinstance(d, ast.Call)
        and isinstance(d.func, ast.Attribute)
        and d.func.attr
        in {"get", "post", "put", "delete", "patch", "options", "head", "api_route"}
        for d in node.decorator_list
    )


def control_flow(node: ast.AST, depth: int = 0) -> tuple[int, int]:
    if isinstance(node, SCOPES):
        return 0, depth
    depth += int(isinstance(node, CONTROLS))
    maximum = depth
    branches = int(
        isinstance(
            node,
            (
                ast.If,
                ast.IfExp,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.match_case,
                ast.comprehension,
            ),
        )
    )
    if isinstance(node, ast.BoolOp):
        branches += len(node.values) - 1
    for child in ast.iter_child_nodes(node):
        # elif 与 if 同级。
        chained = (
            isinstance(node, ast.If)
            and isinstance(child, ast.If)
            and child in node.orelse
        )
        count, nested = control_flow(child, depth - int(chained))
        branches += count
        maximum = max(maximum, nested)
    return branches, maximum


def metrics(node: Function, route: bool) -> Iterator[tuple[str, int]]:
    args = node.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    params.extend(a for a in (args.vararg, args.kwarg) if a)
    params = [p for p in params if p.arg not in {"self", "cls"}]
    if node.returns is None or any(p.annotation is None for p in params):
        yield "PY-TYPE", 1
    yield "ARGS", len(params)
    start = node.lineno
    if route:
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        start = body[0].lineno if body else node.lineno
    yield "ROUTE" if route else "FUNCTION", (node.end_lineno or start) - start + 1
    flow = [control_flow(stmt) for stmt in node.body]
    yield "COMPLEX", 1 + sum(n for n, _ in flow)
    yield "DEPTH", max((d for _, d in flow), default=0)
