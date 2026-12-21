"""两端的规则名称、阈值和存量问题标识共用一份定义。"""

from __future__ import annotations

from dataclasses import dataclass, replace

ERRORS = {
    "PARSE": "无法解析源码",
    "PY-LAYER": "违反后端分层依赖方向",
    "PY-HTTP": "FastAPI 或 Starlette 只属于 API 层",
    "PY-ENV": "环境配置由配置层读取，模型、领域与 DAO 通过参数接收",
    "PY-IO": "领域计算不得访问文件、网络、数据库或子进程",
    "PY-ROUTE": "业务锁、限流或任务调度移到 exec",
    "PY-SQL": "数据库访问移到 DAO",
    "TS-LAYER": "前端运行时依赖越层",
    "TS-DOM": "API 不应操作页面或弹出提示",
    "TS-QUEUE": "业务队列和会话状态移到控制层",
    "TS-RESULT": "公开请求应返回 Promise<ApiResult<T>>，请求错误不得向外抛出",
    "TS-HTTP": "渲染进程必须经统一鉴权客户端请求",
    "TS-NODE": "渲染进程只能通过预加载接口使用系统能力",
}
WARNINGS = {
    "PY-TYPE": "补齐函数的参数或返回类型",
    "PY-SSE": "将 SSE 帧编码移到 HTTP 适配层",
    "PY-STATE": "检查应用状态依赖，可显式注入所需资源",
    "PY-FLOW": "复查路由中的分支、循环或多个动作",
    "TS-TYPE": "补充明确的公开请求返回类型",
    "TS-ANY": "缩小显式 any 的使用范围",
    "TS-FLOW": "复查计时、循环或请求编排的归属",
    "TS-VIEW": "检查组件中的业务请求能否移到组合函数",
    "TS-UTILITY": "检查工具模块对具体请求实现的依赖",
}
# (提示, 一般警告上限, 严重警告上限)。度量值超过阈值才提示。
LIMITS = {
    "FILE": ("文件行数", 300, 500),
    "VUE": ("组件行数", 400, 600),
    "FUNCTION": ("函数行数", 40, 80),
    "ROUTE": ("后端路由体行数", 10, 20),
    "ENDPOINT": ("前端请求函数行数", 15, 30),
    "ARGS": ("参数个数", 5, 8),
    "DEPTH": ("控制流嵌套", 3, 5),
    "COMPLEX": ("分支复杂度", 10, 20),
}


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    line: int
    symbol: str
    rule: str
    detail: str = ""
    value: int = 1

    @property
    def key(self) -> str:
        # 行号只用于定位。调整注释不应把旧问题变成新问题。
        return " | ".join(filter(None, (self.rule, self.symbol, self.detail)))

    @property
    def level(self) -> str:
        if self.rule in ERRORS:
            return "error"
        if self.rule in LIMITS and self.value > LIMITS[self.rule][2]:
            return "high"
        return "warning"

    @property
    def message(self) -> str:
        if self.rule in LIMITS:
            title, limit, high = LIMITS[self.rule]
            return f"{title} {self.value}，建议 ≤ {limit}，重点审查 > {high}"
        return ERRORS[self.rule] if self.rule in ERRORS else WARNINGS[self.rule]


def consolidate(findings: list[Finding]) -> list[Finding]:
    """同一函数的相同违规按次数计，度量值取最大值。"""
    grouped: dict[tuple[str, str], Finding] = {}
    for item in findings:
        key = (item.path, item.key)
        previous = grouped.get(key)
        if item.rule in LIMITS:
            if item.value <= LIMITS[item.rule][1] or (
                previous and item.value <= previous.value
            ):
                continue
        elif previous:
            item = replace(previous, value=previous.value + item.value)
        grouped[key] = item
    return sorted(grouped.values(), key=lambda x: (x.path, x.line, x.key))
