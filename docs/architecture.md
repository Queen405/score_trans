# MVC 架构与数据流

[文档目录](README.md) · [代码导航](file-by-file.md) · [术语与数据关系](../CONTEXT.md)

## 系统边界

桌面应用把 Vue 编辑界面、Electron 系统操作和 Python 乐谱服务分开。FastAPI 监听本机回环地址。Audiveris 作为独立 Java 进程处理五线谱图像。官网是独立构建的静态站点。

```mermaid
flowchart TD
    V["Vue 视图与组件"] --> C["组合函数与 Pinia 操作"]
    C --> A["类型化 API 客户端"]
    C --> P["预加载层 window.api"]
    P --> E["Electron 主进程"]
    E -->|启动与停止| H["FastAPI 路由"]
    A -->|本机 HTTP 与 SSE| H
    H --> X["exec 请求编排"]
    X --> S["services 业务服务"]
    S --> D["domain 谱面规则"]
    S --> Q["dao 数据访问"]
    S --> F["文件、Audiveris 与模型服务"]
    Q --> B["SQLite"]
```

| MVC 职责 | 桌面端 | 后端 |
| --- | --- | --- |
| 模型 | 工作区、设置、历史身份、编辑状态和接口类型 | 乐谱实体、领域规则、请求与响应模型、存储 |
| 视图 | `views` 组装页面，`components` 展示谱面、表单和交互结果 | 提供结构化数据、可定位的诊断与 SVG 场景结果 |
| 控制器 | `composables` 管理操作时序、取消、提交、恢复和提示 | `api` 适配 HTTP，`exec` 编排一次请求或后台任务 |

Electron 主进程管理窗口、后端生命周期、文件对话框和更新。预加载层按 [IPC 契约](../desktop/src/shared/ipc.ts)导出必要能力。渲染进程经[统一客户端](../desktop/src/renderer/src/api/client.ts)访问后端，文件和流式请求同样需要鉴权。

## 后端依赖方向

下表列出跨层导入集合。具体检查由[架构测试](../tests/test_architecture.py)执行。

| 目录 | 可导入的其他项目层 | 责任边界 |
| --- | --- | --- |
| `api` | `exec`、`models`、`config` | 请求校验、鉴权、错误响应、异步调度 |
| `exec` | `services`、`models`、`utils`、`config` | 一次请求的步骤、任务进度和结果注册 |
| `services` | `domain`、`dao`、`models`、`utils`、`config` | 可复用业务操作、文件、外部进程、渲染与导出 |
| `domain` | `models`、`utils` | 解析、转换、计时、记谱规则等纯计算 |
| `dao` | `models`、`utils` | 查询、行映射、事务和写入 |
| `models` | 无 | 跨层数据、异常、协议和实体 |

服务层读取或解压输入文件后，把文本、节点或乐谱对象传给领域层。FastAPI 独有的异常由路由处理。需要等待结果的阻塞操作在线程中执行，长任务用任务 ID 与进度事件表达。通用工具不依赖应用配置。

## 一次识别如何进入工作台

1. `POST /files/upload` 接收输入，PDF 可以拆成多个源页。批次记录源页顺序，每页有独立的输入文件 ID。
2. 本地识别通过 `POST /pipeline/by-file-id` 或 `POST /pipeline` 提交。AI 视觉转写通过 `POST /ai/transcribe` 提交。任务状态和结果由 `/tasks` 系列接口读取。
3. MusicXML 输入跳过图像识别。图像识别由 Audiveris 产生 MusicXML 和可用的原谱关联信息。启用文字识别时，OCR 读取原始图像。视觉转写的输出是简谱草稿。
4. 桌面端按任务 ID 接受完成事件，区分 `recognition`、`pipeline`、`transcription`。多页结果按源页顺序合并。后完成的任务不能把用户等待期间编辑的正文覆盖掉。
5. 页面注册时，每个 `RenderedA4FilePage` 将 SVG 与可选的定位文件成对传递。某页没有映射时，后面的定位文件仍然属于原来的页。

## 正文、谱面和声音如何对应

- **读入**。`part_sections.py` 确定分页、分谱与原文范围。`DocumentState` 在分谱间传递调、拍与速度。每个分谱建立独立的 `ScoreState`，落小节后重建 `MeasureDraft`。反复与跨小节连线各自保存需要延续的信息。
- **写出**。`written_measures` 决定哪些小节占一行以及何时输出调拍与速度。正文写出和来源锚点共用这一顺序。歌词另行生成，原文定位使用 UTF-16。
- **绘制**。`plan_document` 准备分谱数据与布局。`RowCursor` 按行推进音符编号和跨行连接，`PageRenderer` 生成页面场景与范围。增量绘制复用页面时，也要恢复对应的行末状态。
- **编辑**。渲染页中的小节索引把场景坐标关联到源页正文。局部编辑记录随已确认的版面保存。具体的失效条件见[预览与局部编辑](live-preview.md)。
- **播放**。MIDI 按展开后的时间轴调度，原谱位置由定位标记还原。每个同时发声的事件有独立的结束时间。详见[播放与定位](midi-playback.md)。

## 状态由谁持有

| 状态 | 持有者 | 失效或提交时机 |
| --- | --- | --- |
| 当前源页和批次 | 工作区 store | 切页时重新派生当前字段，保留批次身份 |
| 编辑器行号、闪烁与选区 | 当前编辑器实例 | 正文变化重新计数，切换目标时取消上次闪烁 |
| PDF 高清图、叠加层、原谱映射 | 对应预览组件与组合函数 | 换源、换页或组件卸载时取消旧请求并释放资源 |
| MIDI 曲目、采样音源 | `usePlayer`、`usePlayerPiano` | 换谱重建时间轴，销毁播放器时释放音频节点 |
| 历史列表、展开详情、拖动 | 各历史组合函数 | 详情请求与排序回执均要核对展开的批次 |
| 批次正文与快照 | `HistoryDao` | 使用同一数据库事务完成所需写入，任一环节失败一起回滚 |

[配置与存储](environment.md)列出了持久化目录。数据库中的文件 ID 只描述引用，文件是否仍然可用必须单独检查。

## 用户消息与日志语言

识别事件、任务进度和错误、语法诊断、转换及修正警告共用 `LocalizedMessage`。其中 `key` 标识消息，`params` 存放数字、记号和文件名等参数，`detail` 可选，存放脱敏技术原文。任务阶段 `stage` 仍用于进度和覆盖图逻辑，不能作为唯一的翻译键。相同阶段可以有不同的开始和完成消息。

桌面端在显示与复制时使用当前语言。服务端消息的双语文案位于 `desktop/src/renderer/src/i18n/messages.json`，每个键依次保存简体中文与英文。桌面专属操作继续使用现有语言包。写运行日志时传入消息和参数，嵌套的动作、原因等也保留消息结构。外部服务异常默认只显示摘要，可展开和复制技术详情。用户输入和文件名不参与翻译。

诊断的定位、恢复及播放判断使用诊断类型和原始位置。面向 AI 的中文上下文独立格式化，不读取界面语言。更改用户消息时运行 `tests/test_localized_messages.py` 和桌面 `pnpm test:utils`，变更接口后重新生成并校验 OpenAPI 类型。

`history.db` 的第 20 版结构加入 `history_page.issues_json`，`tasks.db` 加入 `message_json` 和 `error_json`。新记录只保存结构化消息。只有升级前 JSON 列为空的记录才读取旧文本，按原文展示，不修改既有内容。显式清空消息会写入空数组或 JSON null，防止旧错误再次出现。旧字段读取保留到不再支持含纯文本记录的数据库为止。
