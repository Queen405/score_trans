# Score Trans 模块维护指南

[架构和依赖方向](architecture.md) · [文件索引](file-by-file.md) · [环境配置](environment.md) · [开发与检查](development.md)

## 从用户操作查入口

表中桌面路径相对 `desktop/src/renderer/src`，后端路径相对 `backend/score_trans`。

| 操作 | 主入口 | 修改前需要确认的行为 |
|---|---|---|
| 新建、切页、删除 | `stores/workspace.ts`、`workspacePages.ts`、`workspaceBatches.ts` | 当前页字段从源页读取，批次状态只保存一份。后台识别仍占用的批次不能因切页被丢弃。 |
| 编辑、转调 | `useDocumentEditing`、`useAutoTranspose`、`domain/rekey*.py` | 编辑器选择区间按 UTF-16 计算。程序回填不能吞掉同一轮的真实输入。 |
| 保存 | `useWorkspaceCommands`、`utils/workspacePersistence.ts`、`utils/historySavePayload.ts` | 保存前等待草稿提交。晚到的响应可以补全新分配的 ID，但不能覆盖用户在等待期间改动的 OCR、源页、版面或文件。 |
| 浏览与恢复历史 | `useHistoryBrowser`、`useHistoryList`、`useRestoredFiles` | 列表无需等总数返回。切页之后忽略旧响应。双击重命名与确认恢复分开处理。 |
| 原谱定位和校正 | `useMarkerCorrection`、`useWorkspaceNavigation`、`usePublicationLinks`、`services/correct` | 先按源页和准确的来源 ID 定位，再映射到渲染页。删除记号必须保留承载它的音符。 |
| 局部编辑 | `useMeasureEditor`、`useMeasureDrawing`、`useMeasureJournal` | 局部改音、保存和重开不改变相邻小节的位置。只有明确请求重新排版时才替换已确认的整谱版面。 |
| 最终渲染与排版 | `usePublicationState`、`useFinalRender`、`useLayoutEditor`、`services/render/batch.py` | 交互预览保留可用小节和定位信息。导出校验输入与已渲染结果是否对应。 |
| 识别和断线恢复 | `useRecognition`、`useRecognitionResults`、`useBatchTranscription`、`useRecognitionPublication` | 按任务 ID 取回结果，按源页顺序传递调号、拍号和上下文。重连不重复提交。 |
| 设置与存储 | `stores/settings*.ts`、`services/settings`、`dao/settings`、`services/storage` | 同一快照校验、写入与构造回执。待重启目录和正在使用的目录分别记录。 |

## 容易互相影响的状态

| 现象 | 先检查 | 回归检查 |
|---|---|---|
| 重排后文件名和正文不对应 | `useHistoryReorder` 先用原顺序还原空段落，再把页 ID 和段落一起移动。`useHistoryDetails` 检查返回批次。 | `desktop/scripts/test-history-actions.mjs` |
| 换页后出现上一页的标记 | `useSourceMarkers` 的下载与文本读取、`usePdfPreview` 的请求和缓存清理 | `desktop/scripts/test-frontend-lifecycle.mjs` |
| 同时编辑多份谱时小节号异常 | `jianpuMeasureIndex` 由各编辑器计算，`jianpuPartCounter` 按声部重新创建。 | `desktop/scripts/test-jianpu-gutter.mjs` |
| 变速、跳转或换谱后高亮错位 | `midiTimeline.ts` 根据原速时间查起音。`usePlayer` 使过期加载和播放失效。 | `desktop/scripts/test-midi-source-map.mjs` |
| 保存失败后正文与快照版本不一致 | `dao/history/history_dao.py` 的事务边界与 `snapshots.py` 使用的连接 | `tests/test_history_snapshot.py`、`tests/test_history_atomic_save.py` |

## 变更的落点

### 增加简谱记号

1. 先确认是新的词法规则、事件语义，还是已有记号的画法。词法入口在 `domain/jianpu_tokens.py` 和 `domain/parse/lexer.py`，演奏记号定义在 `domain/mark_catalog.py`。
2. `domain/parse/jianpu_text.py` 负责文档入口。小节、声线、待决记号和容错状态见 `score_state.py`。写出正文和来源区间必须基于同一事件顺序。
3. 对照 `domain/parse/xml_*.py` 与 `domain/write/xml_*.py` 双向检查。钢琴大谱表的谱表归属见 `domain/write/grand_staff.py`，并行声部的游标与回退见 `xml_timeline.py`。
4. 同批核对桌面高亮、选区、移调、播放、小节计数、中英文帮助、项目语法文档、独立官网和 QQ Bot 公开知识库。助手新会话与视觉转写的普通、紧凑重试提示词分别检查。
5. 更新 `tests/fixtures/jianpu-pages.json` 时将同一文件放入官网 `tests/jianpu-pages.json`。两个仓库各自独立运行。只支持当前写法，不自动改写用户旧谱。

### 增加排版项

- 先修改 `models/render/layout.py` 和 `services/render/options.py`。完整请求通过 `A4LayoutOptions.from_request` 换算，识别、校正与手工输入共用该入口。
- `publication_style.py` 负责把物理尺寸换算成页面单位。`engraving` 按几何、分行、分页和绘制拆分。`publication_files.py` 只接收排好版的场景，文件写出不再调用第二次排版。
- `layout_key` 描述版面，桌面 `publicationKey` 还包含记谱选项和小节号。修改输出字段时分别核对渲染复用、历史重开和导出。`measure_number_mode` 的有效值为 `all`、`row_start`、`none`。
- 比较 `tests/fixtures/publication/cases.json` 中全部页面。先定位差异来自布局还是画法，再决定是否需要更新样本。不要直接用新输出替换失败的断言。

### 增加模型或任务

- `services/ai/core/registry.py` 维护视觉转写与助手的提供方。`services/ocr/providers` 独立处理文字识别。`utils/openai_request.py` 仅构造共用请求，模型参数和截断处理留在提供方。
- `models/tasks/schemas.py` 用 `kind` 区分任务结果。结果只随详情返回。修改后在 `desktop` 运行 `pnpm generate:api-types`，同步结果判别和实际行为测试。
- 进度可以合并写入。终态只能提交一次，完成后到达的进度不能复活任务。长期连接共用 `api/sse.ts` 处理分帧、取消和资源释放。

## 如何验证

| 关注点 | 检查 |
|---|---|
| 层间边界 | `tests/test_architecture.py` |
| 设置和文件一致性 | `tests/test_storage_change.py`、`tests/test_cache_service.py`、`tests/test_history_atomic_save.py`、`desktop/scripts/test-ipc-contract.mjs` |
| 解析与往返 | `tests/test_jianpu*.py`、`tests/test_convert*.py`、`tests/test_multi_part_roundtrip.py`、`tests/test_ai_document.py` |
| 出版 | `tests/test_render*.py`、`tests/test_publication*.py` 和多份真实例谱的视觉核对 |
| 桌面 | `pnpm test:utils`、`pnpm build`、`pnpm test:file-cache`、`pnpm test:workspace` |
| 独立官网 | 在官网仓库执行 `pnpm build`、`pnpm test:hero-demo` 和 `pnpm test:downloads` |
| 发布 | `pnpm test:release-tools` 使用模拟服务，发布前另查实际标签和版本。见 [发布指南](../RELEASE.md)。 |

## 写注释

模块头说明归属和输入输出。涉及坐标系、索引起点、异步时序或谱表语义的函数，在实现附近解释约束。比如“小节框保存的是源页正文内偏移，拼接整谱后再换算到编辑器的 UTF-16 区间”。避免逐行翻译代码，删除实现时一起删除对应的历史解释。
