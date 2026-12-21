# 开发规范

[文档目录](README.md) · [MVC 架构](architecture.md) · [审查与自动检查](code-review.md)

## 写代码前先确定职责

沿着一次用户操作，从入口找到负责决策、持有状态、计算结果和执行 I/O 的模块。保持[后端依赖表](architecture.md)的方向。共享数据放在对应端的模型中，跨层传递必要参数。不要为满足目录层数增加没有含义的转发函数。

| 要解决的问题 | 后端归属 | 桌面端归属 |
| --- | --- | --- |
| 请求发送、路由和传输 | `api` 负责校验、注入、HTTP 响应与错误转换 | `api` 声明接口，`client.ts` 和 `sse.ts` 负责鉴权、解码与传输 |
| 操作时序、条件与取消 | `exec` 编排一次请求或任务 | `composables` 编排提交、恢复、取消和过期结果处理 |
| 可复用业务操作 | `services` 负责文件、渲染、模型和外部进程 | 业务组合函数组织工作区操作，共享状态的操作可以放在相应 Store |
| 计算与判断 | `domain` 只使用已有输入，`utils` 提供通用工具 | `utils` 提供可独立测试的计算，不主动绑定业务 Store |
| 状态与数据 | `dao` 负责查询、事务与写入，`models` 提供数据、异常和协议 | `stores` 持有共享状态，`models` 提供接口与业务类型 |
| 界面与系统能力 | 输出结构化数据、诊断、SVG 等结果 | `views` 组装页面，`components` 展示和管理局部交互，系统能力通过 IPC 调用主进程 |

具体入口见[后端约定](../backend/AGENTS.md)和[桌面端约定](../desktop/AGENTS.md)。

## 接口中允许保留哪些逻辑

**后端**。路由注册请求方法和地址，声明 HTTP 参数，注入动作并返回响应。鉴权、中间件、统一异常处理和 SSE 格式属于这一层。需要等待的同步阻塞操作交给线程。只有确实无需等待的工作才作为后台操作处理。调整任务并发量或决定何时允许清缓存属于请求编排。

[转换路由](../backend/score_trans/api/convert/routes.py)的批量接口可作为参照。

```python
@router.post("/musicxml-to-jianpu/batch", response_model=MusicXmlBatchConvertResponse)
async def musicxml_batch_to_jianpu(
    req: MusicXmlBatchConvertRequest,
    actions: ConvertActions = Depends(get_convert_actions),
) -> MusicXmlBatchConvertResponse:
    return await asyncio.to_thread(actions.musicxml_batch_to_jianpu, req)
```

**前端**。公开请求声明地址、方法、参数、返回类型和可选取消信号。查询参数编码、协议字段映射、事件分帧、传输错误归一化可以留在 API 内。对外使用 `Promise<ApiResult<T>>`。调用方在已有异常边界使用 `requireData`。界面负责提示和翻译。

[转换客户端](../desktop/src/renderer/src/api/convert.ts)中的请求只负责访问一个端点。

```typescript
musicxmlToJianpu(
  req: MusicXmlToJianpuRequest,
): Promise<ApiResult<MusicXmlToJianpuResponse>> {
  return apiFetch('/convert/musicxml-to-jianpu', { method: 'POST', json: req })
}
```

| 发现的代码 | 应如何调整 |
| --- | --- |
| 路由读取 `request.app.state`，在锁内更新 OMR 并行上限 | 注入并发控制对象，由执行层更新设置与限流器 |
| API 用 `document.createElement('a')` 触发下载 | 请求返回文件，导出操作负责下载并释放对象 URL |
| API 维护各页写入队列或自行决定任务重试 | 请求暴露单次操作，控制层协调先后顺序、失败和取消 |
| 工具函数调用 `useWorkspaceStore()` 查当前页 | 调用方传入源页数据或明确的依赖 |
| 业务服务拼接 SSE 的 `data:` 和心跳帧 | 服务输出类型化事件，HTTP 适配层负责序列化 |

## 函数、状态与异常

- 函数以操作命名。编排函数保留同一层次的步骤，把可单独描述、独立变化的计算和 I/O 分开。避免用大量回调、可选布尔参数和整个应用对象传递隐含依赖。
- 参数较多时按业务含义组织。公开方法标注参数与返回类型。Python 使用 `snake_case`，TypeScript 使用 `camelCase`，组合函数使用 `useXxx`，类型与类使用 `PascalCase`。布尔判断优先使用 `is`、`has`、`can` 等语义。
- 同一状态只设一个可写来源。能从源页、批次和选择派生的值使用计算属性。把请求、定时器、对象 URL 和订阅交给明确的持有者。换页、取消、卸载和后端重启后都要处理迟到结果。
- 业务层通过项目异常和结构化消息传递失败，界面根据当前语言展示。日志不记录令牌、完整请求、私有文件内容或未脱敏异常。
- 注释说明业务原因、偏移单位、事务边界或并发约束。删除过期注释和不可达入口。替换功能同步清理旧实现、依赖、测试和文档，保留有依据的用户数据迁移。
- 核对功能行为、调用入口和相邻边界。不要通过拆成无意义的小函数或移动文件来降低度量值。跨页、小节局部编辑、预览、语法和发布另按[维护指南](maintenance.md)验证。

## 用户数据保护与升级验收

- 保留安装目录与默认 UserData 的绑定。用户设置的数据、缓存、导出和各引擎目录优先。外部路径失效时提示重试或显式选择，禁止静默回退或初始化空库。多个安装实例不得自动串用资料库。
- 覆盖更新和修复安装保留数据库、原谱、编辑结果、设置、API Key、对话、任务、导出、备份及引擎。主动卸载 Windows 版继续删除默认引擎、引擎安装配置和下载缓存，禁止扩大到外部自定义目录。软件升级不得强制迁移、升级或下载引擎。
- 原谱在数据目录 originals 中，清理只允许删除已确认可再生的中间文件。保留旧缓存 uploads，供未升级的旧库恢复。只有明确终止支持这些数据并验证迁移完成后，才可移除旧库导入逻辑。删除前核对实际路径、嵌套、链接、目录联接和清理边界。
- 数据库变更先检查版本、锁和空间，备份 SQLite 已提交状态（含 WAL），验证备份，在隔离副本迁移，全组校验后切换。失败或中断可恢复。拒绝未经验证的降级。禁止重写历史简谱、原始 MusicXML、编辑内容、定位和排版。新增持久化类型必须明确存储、迁移、备份、恢复、清理和卸载规则。
- 先读 [存储升级说明](storage-upgrade.md)。更新测试只用隔离数据或经授权的副本。禁止输出密钥、上传数据库、原谱或备份。必须验证实际内容、文件哈希、引擎可用性和自定义路径，不能只核对数量。发布前在一次性环境完成上一正式版覆盖升级及卸载回归，关键检查失败禁止发布。
