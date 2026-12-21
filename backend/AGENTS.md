# Score Trans 后端开发约定

适用于 `backend/`。先读[完成条件](../docs/code-review.md)、[开发规范](../docs/coding-standards.md)和[依赖方向](../docs/architecture.md)。以下路径均相对 `backend/score_trans/`。

## 新增或修改一次请求

1. `models/<功能>/schemas.py` 声明请求和响应。DTO、领域实体和可跨层使用的协议放在 `models`。异常集中在 `models/common/errors.py`。
2. `api/<功能>/routes.py` 声明路由与 HTTP 参数，通过 `api/dependencies.py` 取得 Actions。只处理协议适配、响应与异常映射。需要等待的阻塞操作在线程中执行。
3. `exec/<功能>/actions.py` 管理请求步骤、业务条件、任务进度、并发协调和结果注册。注入服务和所需的运行资源，避免把整个 Web 应用传到下层。返回结构化结果，上报标准或项目异常。
4. `services` 组织可复用操作和外部 I/O。文件解压和 XML 解析使用受限的安全入口。乐谱计算交给 `domain`，数据库操作交给 `dao`。两者之间不相互调用。
5. `domain` 只消费已解码输入，使用明确参数传递配置、时值和跨页状态。`dao` 负责行映射和原子写入。不要在 `utils` 隐藏某个业务的流程。

## 函数与验证

- 参数和返回值标注类型，优先使用 `X | None`、`@dataclass(slots=True)`。公开请求模型复用已有字段定义。禁止依靠 `assert` 校验外部输入。
- 服务和领域代码只产生结构化结果与错误。HTTP 状态、SSE 帧和响应头留在 API 边界。用户消息保留消息键、参数和脱敏详情。
- 变更路由时核对鉴权、请求上限、阻塞调度和 OpenAPI。先更新后端模型，再从 `desktop/` 运行 `pnpm generate:api-types`，随后验证契约。
- 从仓库根目录运行[统一检查](../docs/code-review.md)，按[回归指南](../docs/maintenance.md)补测。简谱变更遵循根目录的多入口同步要求。
