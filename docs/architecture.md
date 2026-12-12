# Score Trans 项目架构

工作区的数据归属和重构验收见 [模块维护指南](refactoring-plan.md)。

## 1. 项目概览

核心依赖：FastAPI、Pillow、PyMuPDF、mido、httpx、fonttools、pyyaml。
文件和路由数量属于易过期的生成指标，不在本文手工维护。

## 2. 技术栈

- **框架**：FastAPI + Uvicorn
- **数据库**：SQLite（settings.db、history.db、ai_chat.db、tasks.db）
- **OMR 引擎**：Audiveris（subprocess 调用，需 JDK 25）
- **AI 转录**：httpx + 多 provider（DashScope / SenseNova / Agnes / OpenAI 兼容 / Mock），无 LangChain 依赖
- **文字 OCR**：httpx 调用 OpenAI 兼容 API（默认 DeepSeek-OCR）
- **前端**：Electron + Vue3（通过 CORS 连接后端）

## 3. 分层架构

```
api/         → 路由模块，纯 HTTP 边界
exec/        → Actions 编排类
services/    → 服务子包（ocr, ai, render, recognize, export, files, history, settings, correct, overlay, tasks, storage, syntax, jianpu）
domain/      → 纯算法（parse/, write/, accidentals, constants, jianpu, jianpu_tokens, measure_counts, mark_catalog, performance_marks, pitch_spelling, provenance, reconciliation, rekey, text_attachments, text_placement, xml_utils）
models/      → Pydantic DTO + dataclass 实体
dao/         → history、settings、tasks、ai chat 等 SQLite DAO
config/      → .env 加载 + ai_prompt.yaml
utils/       → 工具模块（bbox, dict_tools, env, json_parsing, media, openai_response, pdf, safe_xml, text）
```

### MVC 与依赖方向

界面负责展示与输入，组合函数和 Actions 协调操作。乐谱、设置和历史数据的规则分别归领域模型、服务和 DAO 管理。Electron 主进程只处理需要系统权限的操作。

| 目录 | 允许导入的其他项目层 | 责任 |
|---|---|---|
| `api` | `exec`、`models`、`config` | HTTP、状态码和错误响应 |
| `exec` | `services`、`models`、`utils`、`config` | 请求顺序、任务提交和取消 |
| `services` | `domain`、`dao`、`models`、`utils`、`config` | 文件、外部引擎和业务服务 |
| `domain` | `models`、`utils` | 已解码乐谱的纯计算 |
| `dao` | `models`、`utils` | SQL 与事务 |
| `models` | 无 | DTO、异常、协议和实体 |

`tests/test_architecture.py` 检查导入方向，`exec` 没有直连 `domain` 的例外。XML/MXL 的文件读取归 `services/files/musicxml.py`。领域层只接收文本、节点或乐谱模型。

## 4. API 端点清单

| 模块 | 前缀 | 端点 | 功能 |
|---|---|---|---|
| health | `/health` | `GET /health` | 健康检查 |
| files | `/files` | `POST /upload`, `GET /{file_id}`, `DELETE /{file_id}` | 文件上传/下载/删除 |
| convert | `/convert` | `POST /musicxml-to-jianpu`, `POST /musicxml-to-jianpu/batch`, `POST /jianpu-to-musicxml` | MusicXML ↔ 简谱互转，批次按原谱页序继承状态 |
| recognize | `/recognize` | `POST /` | 乐谱图片/PDF → MusicXML（OMR） |
| render | `/render` | 多个端点（jianpu-svg / jianpu-text-svg / batch-a4 / final-output 等） | 简谱 → SVG 渲染 |
| pipeline | `/pipeline` | `POST /`、`POST /by-file-id` | 提交识别与排版任务 |
| ai | `/ai` | `POST /transcribe`、聊天会话 | AI 视觉 LLM 转录与助手对话 |
| export | `/export` | `POST /midi`、`POST /musicxml`、`POST /pdf`、`POST /rendered-pdf`、`POST /rendered-images` 等 | 导出 MIDI / MusicXML / 文本 / PDF / PNG |
| history | `/history` | 多个端点（批次/页面/渲染页/OCR CRUD） | 历史记录管理 |
| settings | `/settings` | `GET /`, `PUT /`, 缓存清理 | 应用配置读写 |
| syntax | `/syntax` | `POST /validate` | 简谱语法诊断 |
| jianpu | `/jianpu` | `POST /rekey` | 换调重记谱 |
| correct | `/correct` | 实体查询与修正提交 | 结构元素修正与 MusicXML patch |
| notation | `/notation` | 乐器画像目录 | erhu/ruan/guzheng 等乐器画像 |
| tasks | `/tasks` | 共享 SSE、批量状态、单任务结果 | 后台任务进度推送 |

### 编辑标记的节奏修正

`/correct/apply` 每次从原始 MusicXML 应用删除及候选选择，再生成简谱、来源映射和渲染。连音删除不仅移除对应标记和时值比例，还按剩余记谱结构恢复实际时值；附点、符头和休止符的节奏变化共用精确的 MusicXML 时间轴修正。删除单个有音高的独立音符时，改为等长可见休止符，删除普通休止符则移除其时值。和弦成员共用起拍，同声线后续音符按修改量移动，其他声线保持原有起拍。必要时精确扩展 divisions，并同步 backup/forward；小节少拍、超拍仍交由现有诊断处理，不自动调整节奏。无法确认连音成员或比例时拒绝应用，不做部分修改。

### 后台任务通信

桌面端通过一条共享的 `/tasks/events` SSE 接收 OMR、AI 和恢复任务的轻量状态；详细识别过程仍使用独立的 `/history/recognition/events`。每个任务的完整结果在收到完成状态后通过 `/tasks/{task_id}` 单独读取，最多一个结果请求同时进行。断线或遗漏事件通过 `POST /tasks/status` 批量核对，最多 200 个任务一批，不逐页轮询。没有等待任务时关闭共享连接。任务提交和阶段通知限制短请求并发，但不占用后端 OMR 并行识别名额。

## 5. 核心数据流

### 原谱识别

1. 上传取得 `file_id`。桌面端通过 `/pipeline/by-file-id` 提交任务，直接上传的调用方使用 `/pipeline`。
2. `exec/pipeline/actions.py` 负责提交任务和注册输出。`exec/pipeline/recognition.py` 中的 `FullPipelineAction` 组织识别、文字提取和转换。`services/recognize` 负责 Java 参数、进程、进度、重试与乐章合并。
3. `services/jianpu/conversion.py` 调用领域解析和写出。`PublicationRenderService` 建立页面场景，`publication_files.py` 从同一批场景写出 SVG 和定位文件。
4. 注册文件时每个 `RenderedA4FilePage` 持有自己的 SVG 和可选映射路径。即使某页没有映射，下一页仍沿用自己的页码。
5. 返回任务详情时以 `result.kind` 区分 `recognition`、`pipeline` 和 `transcription`。桌面工作台按源页顺序处理跨页继承，恢复任务时复用已提交的 ID。

Audiveris 以无窗口批处理方式执行栅格谱面的 OMR 符号识别，并导出 MusicXML、透明叠加图和
来源映射。上传 PDF 时，Python 先将它拆成 PNG 再提交给
Java。`f`、`mf`、`mp`、`ff` 等标准力度记号继续由 Audiveris 的 `DYNAMICS_*` 符号分类
识别。歌词、标题、排练号、和弦名和速度文字由 Python OCR 处理。`/recognize` 只返回 OMR
MusicXML，Python OCR 在 pipeline、convert 和 render 路径中按请求使用。

### 简谱读写与排版

- `part_sections.py` 给出分谱在正文中的范围。每个分谱持有独立的 `ScoreState`，每次落小节后新建 `MeasureDraft`。跨小节的反复和连线由单独的状态对象保存。预览保留出错小节的位置，试听按声线静音，严格解析向调用方报告错误。
- `domain/write/emission_lanes.py` 中的 `written_measures` 决定哪些小节占一行以及哪些行包含调号、拍号和速度变化。写出正文和恢复原谱锚点共用这份规则。
- `services/render/engraving/document_layout.py` 计算整份文档的分行和分页方案。`RowCursor` 按行推进音符编号和未闭合的连线，`PageRenderer` 生成场景、范围及页级缓存。复用缓存时，下一行从已缓存行的结束状态继续。

### AI 转录流程

`services/ai/transcription` 分开处理预处理、逐页规范化、语义校验与合并。分页和分谱是并行文档结构的一部分。每页保留声部和时值，合并时按源页顺序传递调号、拍号和速度。对话、视觉转写与文字 OCR 共享请求构造，分别处理各自的响应和重试。

## 6. 核心领域模型

```
JianpuScore（乐谱）
  ├── title, target_key, source_key, beats, beat_type
  ├── measures: list[Measure]
  │     ├── source_number, display_measure_number, duration
  │     ├── events: list[Event]
  │     │     ├── kind ("note" | "rest"), duration: Fraction
  │     │     ├── pitches: list[JianpuPitch]
  │     │     │     └── degree, octave, accidental, midi
  │     │     ├── tie_start/stop, slur_start/stop
  │     │     ├── dynamic, articulation, lyric
  │     │     └── ornaments, technical
  │     ├── beats: list[Beat]
  │     └── text_blocks: list[TextBlock]
  └── text_blocks: list[TextBlock]
```

## 7. 外部工具依赖

| 工具 | 用途 | 调用方式 |
|---|---|---|
| Audiveris | OMR 识别（乐谱→MusicXML） | 开发环境使用 Gradle，打包后使用内置运行时 |
| JDK 25 | Audiveris 运行时 | SCORE_TRANS_JAVA_HOME 或打包运行时 |
| 视觉 LLM | AI 转录乐谱→简谱 | HTTP API（httpx，多 provider） |
| Python OCR API | 提取乐谱文字块 | HTTP API（httpx） |

## 8. 前端架构

- `desktop/src/shared/ipc.ts` 定义进程间调用的参数与响应。主进程登记处理器，预加载脚本只暴露 `window.api`。
- `views` 组装视图，`components` 处理交互，`composables` 控制每个操作的生命周期。`useWorkspaceStore` 保留统一入口，`workspacePages.ts` 和 `workspaceBatches.ts` 分别管理源页与批次。
- `models/openapi.ts` 由 FastAPI 生成。`api/client.ts` 返回 `{ data, error }`，调用方在能展示错误或重试的位置使用 `requireData`。`api/sse.ts` 只解码与释放流，各业务流程独立安排超时、重连和轮询。
- `/render/batch-a4` 的整谱输入包括排版、记谱设置、小节号模式和起始序号。`layout_key` 只描述纸张与排版，不能单独判断渲染结果可否复用。
- 局部编辑通过 `/render/batch-measure-preview` 和小节修改记录更新当前小节。保存、切页和重开复用已确认的版面。主动重渲染才重新排版。交互预览保留可用小节及错误定位，正式导出先校验。
- `composables/editor` 管理输入、视口、选区和高亮。`jianpuMeasureIndex` 供当前编辑器的页码摘要和行号栏共用。每次切换声部都新建计数器。
- `composables/preview` 管理原谱位图、PDF 缓存、叠加层和定位动画。`useSourceMarkers` 在映射文件下载和文本解码后分别检查取消状态。播放的音频节点由 `usePlayerPiano` 管理，时间轴和高亮映射随曲目更换。

## 9. 组合根与存储

`exec/composition.py` 复用进程内的文件、历史和设置服务。`api/dependencies.py` 提供请求依赖。数据目录和缓存目录的切换过程见 [环境配置](environment.md)。源页、历史页和排版页的定义见 [领域用语](../CONTEXT.md)。

`HistoryDao` 为一次操作建立事务。`queries`、`batch_writes`、`page_writes`、`reorder` 和 `snapshots` 共用调用方传入的连接。需要快照的正文保存与快照写入一起提交，任一步失败都回滚。自动保存沿用原有的快照策略。

## 10. 自动化检查

Windows 质量任务执行 Ruff、pytest、ESLint、OpenAPI 一致性、Vue 类型检查、工具测试、桌面构建、Electron 文件缓存与工作台流程。默认分支和版本标签在打包前检查版本占用。独立官网在自己的仓库构建并运行浏览器测试。具体命令见 [开发指南](development.md)。
