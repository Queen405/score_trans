# Score Trans 项目架构

> 初始分析：2026-06-05 | 架构复核：2026-06-28

## 1. 项目概览

核心依赖：FastAPI、Pillow、PyMuPDF、mido、httpx、fonttools、pyyaml。
文件和路由数量属于易过期的生成指标，不在本文手工维护。

## 2. 技术栈

- **框架**：FastAPI + Uvicorn
- **数据库**：SQLite（settings.db + history.db）
- **OMR 引擎**：Audiveris（subprocess 调用，需 JDK 25）
- **AI 转录**：httpx + 多 provider（DashScope / SenseNova / Agnes / OpenAI 兼容 / Mock），无 LangChain 依赖
- **文字 OCR**：httpx 调用 OpenAI 兼容 API（默认 DeepSeek-OCR）
- **前端**：Electron + Vue3（通过 CORS 连接后端）

## 3. 分层架构

```
api/         → 路由模块，纯 HTTP 边界
exec/        → Actions 编排类
services/    → 服务子包（ocr, ai, render, recognize, export, files, history, settings, correct, overlay, tasks, storage, syntax, jianpu）
domain/      → 纯算法（parse/, write/, accidentals, constants, jianpu, jianpu_tokens, measure_counts, musicxml, performance_marks, pitch_spelling, provenance, reconciliation, rekey, text_attachments, text_placement, xml_utils）
models/      → Pydantic DTO + dataclass 实体
dao/         → history、settings、tasks、ai chat 等 SQLite DAO
config/      → .env 加载 + ai_prompt.yaml
utils/       → 工具模块（bbox, dict_tools, env, json_parsing, media, openai_response, pdf, safe_xml, text）
```

### 依赖方向

```
api  →  exec  →  services  →  dao / domain / models
```

- `api/` 只依赖 `exec/`（通过 `dependencies.py` 工厂函数）
- `exec/` 编排 `services/` 和 `domain/`
- `services/` 可调用 `domain/`（纯算法）和 `dao/`（持久化）
- `domain/` 以纯算法为主，但 `domain/xml_utils.py` 和文件门面仍有文件/MXL I/O，属于待整改边界
- `dao/` 只依赖 `models/` 和标准库

## 4. API 端点清单

| 模块 | 前缀 | 端点 | 功能 |
|---|---|---|---|
| health | `/health` | `GET /health` | 健康检查 |
| files | `/files` | `POST /upload`, `GET /{file_id}`, `DELETE /{file_id}` | 文件上传/下载/删除 |
| convert | `/convert` | `POST /musicxml-to-jianpu`, `POST /musicxml-to-jianpu/batch`, `POST /jianpu-to-musicxml` | MusicXML ↔ 简谱互转，批次按原谱页序继承状态 |
| recognize | `/recognize` | `POST /` | 乐谱图片/PDF → MusicXML（OMR） |
| render | `/render` | 多个端点（jianpu-svg / jianpu-text-svg / batch-a4 / final-output 等） | 简谱 → SVG 渲染 |
| pipeline | `/pipeline` | `POST /` | 一键全流程 |
| ai | `/ai` | `POST /transcribe`、聊天会话 | AI 视觉 LLM 转录与助手对话 |
| export | `/export` | `POST /midi`, `POST /musicxml`, `POST /text`, `POST /pdf`, `POST /png` 等 | 导出 MIDI / MusicXML / 文本 / PDF / PNG |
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

### 用户消息与日志语言

识别事件、任务进度和错误、语法诊断、转换及修正警告共用 `LocalizedMessage`。其中 `key` 标识消息，`params` 存放数字、记号和文件名等参数，`detail` 可选，存放脱敏技术原文。任务阶段 `stage` 仍用于进度和覆盖图逻辑，不能作为唯一的翻译键。相同阶段可以有不同的开始和完成消息。

桌面端在显示与复制时使用当前语言。服务端消息的双语文案位于 `desktop/src/renderer/src/i18n/messages.json`，每个键依次保存简体中文与英文。桌面专属操作继续使用现有语言包。写运行日志时传入消息和参数，嵌套的动作、原因等也保留消息结构。外部服务异常默认只显示摘要，可展开和复制技术详情。用户输入和文件名不参与翻译。

诊断的定位、恢复及播放判断使用诊断类型和原始位置。面向 AI 的中文上下文独立格式化，不读取界面语言。更改用户消息时运行 `tests/test_localized_messages.py` 和桌面 `pnpm test:utils`，变更接口后重新生成并校验 OpenAPI 类型。

`history.db` 的第 20 版结构加入 `history_page.issues_json`，`tasks.db` 加入 `message_json` 和 `error_json`。新记录只保存结构化消息。只有升级前 JSON 列为空的记录才读取旧文本，按原文展示，不修改既有内容。显式清空消息会写入空数组或 JSON null，防止旧错误再次出现。旧字段读取保留到不再支持含纯文本记录的数据库为止。

## 5. 核心数据流

### Pipeline 全流程

```
用户上传图片/PDF
  → UploadService.save()
  → RecognizeScoreAction.execute()
    → AudiverisService.recognize()（subprocess）
    → 得到 MusicXML
  → MusicXmlToJianpuAction.build_scores()
    → domain/musicxml.musicxml_path_to_scores() → JianpuScore 列表
    → Python OCR provider 提取标题、歌词、表情等文字块
  → score_to_jianpu_text() → 简谱文本
  → PublicationRenderService.render_score_svg() → SVG + 渲染映射
  → 返回 { musicxml_file_id, jianpu_text, jianpu_file_id, svg_file_id, render_map_file_id }
```

Audiveris 以无窗口批处理方式执行栅格谱面的 OMR 符号识别，并导出 MusicXML、透明叠加图和
来源映射。上传 PDF 时，Python 先将它拆成 PNG 再提交给
Java。`f`、`mf`、`mp`、`ff` 等标准力度记号继续由 Audiveris 的 `DYNAMICS_*` 符号分类
识别。歌词、标题、排练号、和弦名和速度文字由 Python OCR 处理。`/recognize` 只返回 OMR
MusicXML，Python OCR 在 pipeline、convert 和 render 路径中按请求使用。

### AI 转录流程

```
用户上传图片/PDF
  → AiActions.transcribe_score()
    → AiTranscriptionService.transcribe()
      → prepare_score_pages()（PDF→PNG 或直接用图片）
      → 每页: VisionJianpuProvider.transcribe_page()（调视觉 LLM）
      → clean_jianpu_text() + validate + merge
    → 合并简谱文本
```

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
| Audiveris | OMR 识别（乐谱→MusicXML） | 开发时通过 Gradle 启动，打包后直接加载分发目录中的 JAR |
| Java 25 | 编译和运行 Audiveris | 构建用完整 JDK，安装包内置 jlink 生成的运行时 |
| 视觉 LLM | AI 转录乐谱→简谱 | HTTP API（httpx，多 provider） |
| Python OCR API | 提取乐谱文字块 | HTTP API（httpx） |

## 8. 前端架构

```
Electron main / preload
          ↓ IPC
Vue views / components
          ↓
Pinia stores（workspace / settings / assistant / log）
          ↓
typed API adapters（统一返回 ApiResult<T>）
          ↓
FastAPI OpenAPI contract
```

- `stores/workspace.ts` 是 Score Workspace Module，集中维护 Source Page、Recognition Batch、历史记录身份和 Render Page 状态。
- `utils/batchRender.ts` 集中构造批量渲染请求，避免 Recognize、Convert、Export 三个页面分别解释分页语义。
- `models/openapi.ts` 由 FastAPI OpenAPI 自动生成；`models/contracts.ts` 提供稳定的前端语义别名，`models/types.ts` 只保留兼容重导出与纯前端类型。
- `api/client.ts` 定义统一的 `{ data, error }` Interface；各 API adapter 不向组件抛异常，组件/Store 在工作流边界通过 `requireData()` 接回原有错误展示流程。

## 9. 组合根与公开接口

- `exec/composition.py` 是后端进程级组合根，复用上传、文件、历史和设置等有状态服务；请求级 Actions 仍由 `api/dependencies.py` 创建。
- `services/render/__init__.py` 只公开渲染门面所需类型，具体 SVG 函数从 `services/render/main.py` 显式导入，减少包级 Interface 泄漏。
- 根目录 `CONTEXT.md` 定义 Source Page、History Page、Render Page 等领域语言，避免“page”在跨层协作中继续混用。

## 10. 自动化质量门禁

`.github/workflows/ci.yml` 在 Windows 环境执行：

1. Ruff 与全部 Pytest；
2. ESLint、Vue TypeScript 类型检查与前端工具测试；
3. OpenAPI 生成类型漂移检查；
4. Electron/Vue 生产构建。
