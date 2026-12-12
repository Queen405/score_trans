# Score Trans 当前文件索引

> 本索引只描述当前实现。历史审计、旧渲染器设计和删除计划不再放在本文件中。
> 分层规则见 [architecture.md](architecture.md)，开放问题与待办见 [issues.md](issues.md)。

## 后端入口

| 目录 | 职责 |
|---|---|
| backend/score_trans/api | FastAPI 路由、依赖注入和统一异常响应 |
| backend/score_trans/exec | 请求级 Actions 和跨服务编排 |
| backend/score_trans/services | 外部工具、渲染、OCR、AI、文件、历史和任务服务 |
| backend/score_trans/domain | 简谱/MusicXML 解析、写出和领域计算 |
| backend/score_trans/models | DTO、实体、协议、错误和跨层类型 |
| backend/score_trans/dao | SQLite 持久化和事务 |
| backend/score_trans/config | 环境变量、默认设置和 AI prompt 配置 |
| backend/score_trans/utils | XML、PDF、JSON、文本和环境加载辅助 |

## API 与 Actions

| 模块 | 入口 | 主要职责 |
|---|---|---|
| api/convert | ConvertActions | MusicXML 与简谱互转 |
| api/recognize | RecognizeActions | 图片/PDF 识别和 OMR 任务 |
| api/render | RenderActions | 简谱 SVG、A4 页面和归一化 |
| api/export | ExportActions | MIDI、MusicXML、PDF、PNG/JPEG 导出 |
| api/pipeline | PipelineActions | 识别到渲染的一键流程 |
| api/history | HistoryActions | 批次、页面、渲染页和 OCR 历史 |
| api/settings | SettingsActions | 设置读取、更新和缓存清理 |
| api/ai | AiActions | AI 转录和聊天会话 |
| api/syntax | SyntaxActions | 简谱语法诊断 |
| api/jianpu | JianpuActions | 换调号时按音高重记谱（自动转调） |
| api/correct | CorrectActions | 结构元素修正与 MusicXML patch |
| api/notation | NotationActions | 乐器画像（erhu/ruan/guzheng 等）目录 |
| api/files | FileActions | 上传、下载、删除和文件存在检查 |
| api/tasks | TaskActions | 后台任务 SSE 进度流 |

## Domain

| 文件 | 职责 |
|---|---|
| domain/jianpu.py | 简谱转换门面；组合 parse/write，不承担 HTTP |
| services/files/musicxml.py | 读取并解码 XML 和压缩谱面 |
| domain/parse/jianpu_text.py、part_sections.py | 文档入口、页眉归属与分谱原文范围 |
| domain/parse/lexer.py、measure_cursor.py、lyrics.py | 头字段、词元定位、反复计数与歌词分段 |
| domain/parse/score_builder.py、append_event.py、finish_measure.py | 容错、声线连接和小节提交 |
| domain/write/notation_body.py、emission_lanes.py、lyric_text.py、text_anchors.py | 声线与小节顺序、正文和歌词写出、来源定位 |
| domain/parse/musicxml.py、xml_events.py | MusicXML 导入与小节事件 |
| domain/parse/xml_timing.py、xml_grace.py、xml_note_marks.py | 时间游标、倚音归属、音符标记 |
| domain/write/jianpu_text.py | JianpuScore 到简谱文本的写出 |
| domain/write/musicxml.py | JianpuScore 到 MusicXML 的写出 |
| domain/jianpu_tokens.py | 时值、附点、延长线、连音组与音高核心 span 定位 |
| domain/voices.py | 声部内多声线（voice）检测与分组：真复调判据（同 staff 跨 voice 时间重叠）、lane 排序 |
| domain/accidentals.py | 变音记号和调式转换 |
| domain/pitch_spelling.py | 音名、调号、书写音高转换与等音重拼 |
| domain/rekey.py | 按调号范围分段，使用 rekey_keys.py、rekey_pitch.py 和 rekey_anchors.py 分别处理调号、音高与 UTF-16 区间；删除调号按管辖调回退，无法转调时回传跳过原因 |
| domain/mark_catalog.py、performance_marks.py | 演奏记号目录与查找 |
| domain/provenance.py | source anchor 和 provenance 合并 |
| domain/text_attachments.py | OCR 文字附件和源区域关联 |
| domain/text_placement.py | A4 文字附件布局 |
| domain/xml_utils.py | XML 命名空间、节点名和文本提取 |

## Services

| 子包 | 当前实现 |
|---|---|
| services/render | main.py 门面、render_service.py 文件输出门面、engraving 唯一渲染引擎 |
| services/ocr | OCR 协议、供应商、提示词与结果解析 |
| services/ai | AI provider 注册、HTTP、视觉转录、合并和校验 |
| services/recognize | Audiveris subprocess、Java 检查和识别辅助 |
| services/export/midi_timeline.py、midi_markers.py、midi_writer.py | 播放顺序、定位标记和 MIDI 轨道写出 |
| services/export/page_output.py | SVG 转图片与 PDF |
| exec/pipeline/actions.py、recognition.py | 任务提交、输出注册和识别执行 |
| services/recognize/pipeline_files.py、source_links.py | 识别产物与未关联原谱记号诊断 |
| services/correct/tuplet_members.py、edit_tuplet.py | 连音组成员定位、时值比例和记号校正 |
| services/files | 文件读写、图片信息、上传索引和缓存 |
| services/history | HistoryDao 的服务门面 |
| services/settings | SettingsDao、环境 fallback 和 provider 配置 |
| services/correct | clef/key/time 修正和 MusicXML patch |
| services/overlay | OMR overlay、source map 和 SVG 生成 |
| services/tasks | 后台任务状态和 SSE 进度 |
| services/storage | 缓存清理与历史文件引用校验 |
| services/syntax | 简谱语法校验服务门面 |
| services/jianpu | 换调重记谱服务门面 |

### 重要渲染文件

| services/render 下的路径 | 职责 |
|---|---|
| main.py、score_input.py | 简谱与原谱输入，预览和固定尺寸输出 |
| batch.py、render_service.py、render_cache.py | 批次编排、页面复用和重新布局 |
| options.py、publication_style.py | 请求换算、字体、单位和间距 |
| engraving/renderer.py、document_layout.py | 整谱排版入口、分谱数据和分页方案 |
| engraving/page_render.py、row_render.py | 页面场景、行游标与增量缓存 |
| engraving/staff_lanes.py、staff_annotations.py | 声线基线、上下边界和声部名称 |
| engraving/spacing.py、spacing_constraints.py | 音符间距、时间列约束和连音组伸展 |
| engraving/spanners.py、span_arcs.py、span_paths.py | 跨行配对、连线避让、滑音与颤音 |
| engraving/mark_graphics.py、mark_primitives.py、mark_paths.py | 演奏记号选择、图元测量与技法路径 |
| engraving/line_breaks.py、pagination.py、staff_layout.py | 分行、分页、声部纵向几何 |
| engraving/draw_system.py、draw_measure.py、draw_event.py | 逐行、逐小节、逐事件绘制 |
| engraving/scene.py、svg_backend.py | 场景和 SVG 序列化 |
| publication_pages.py、publication_files.py、page_files.py | 小节与页面投影、写盘和文件注册 |

## Models 与 DAO

| 目录/文件 | 职责 |
|---|---|
| models/score.py | JianpuScore、Measure、Event、JianpuPitch、TextBlock |
| models/*/schemas.py | API 请求/响应模型 |
| models/history/entities.py | HistoryBatch、HistoryPage 等持久化实体 |
| models/common/errors.py | 外部工具、OCR、AI、渲染和校验错误 |
| models/common/paths.py | 项目、用户数据和缓存路径 |
| models/jianpu/types.py | RekeyResult 与跳过原因，供 domain/service/api 共用 |
| dao/history/history_dao.py | 批次与页面事务，查询见 queries，写入见 batch_writes、page_writes，重排见 reorder，快照见 snapshots |
| dao/settings/settings_dao.py | 键值设置与事务快照 |
| dao/tasks/task_dao.py | 后台任务状态 |
| dao/ai/chat_dao.py | AI 会话和消息 |
| dao/snapshot.py、services/storage/relocation.py | 用户切换目录时复制当前数据库和上传文件 |

## 桌面端

| 目录 | 职责 |
|---|---|
| desktop/src/main | Electron 主进程、后端生命周期、导出 IPC、目录选择与重启切换 |
| desktop/src/shared/ipc.ts、desktop/src/preload | 进程通信契约和 window.api |
| desktop/src/renderer/src/api | typed API adapter，返回 ApiResult |
| desktop/src/renderer/src/models | OpenAPI 生成类型、contracts 语义别名、types 稳定重导出 |
| desktop/src/renderer/src/stores/workspace.ts | 多页、批次、历史身份和渲染 stale 状态 |
| desktop/src/renderer/src/stores/settings.ts | 设置加载、草稿和保存 |
| desktop/src/renderer/src/views/ConvertView.vue | 编辑、渲染、导出、历史恢复和保存 |
| desktop/src/renderer/src/views/RecognizeView.vue | 上传、识别任务、批次渲染和历史同步 |
| desktop/src/renderer/src/views/SyntaxView.vue | 语法指南和示例 |
| desktop/src/renderer/src/composables/app | 窗口控制、主题和退出确认 |
| desktop/src/renderer/src/composables/editor | 编辑器输入、视口、选区、原谱关联与高亮 |
| desktop/src/renderer/src/composables/preview | 原谱、PDF 和叠加层资源，出版预览定位与播放高亮 |
| desktop/src/renderer/src/composables/recognition | 识别缩略图、源页旋转与重新上传 |
| desktop/src/renderer/src/composables/syntax | 乐器目录、搜索索引、结果定位与复制 |
| desktop/src/renderer/src/composables/useHistoryBrowser.ts | 与 useHistoryDetails、useHistoryReorder、useHistoryRename、useHistoryDeletion 配合恢复历史 |
| desktop/src/renderer/src/components/JianpuEditor.vue | 简谱编辑视图和对外选区接口 |
| desktop/src/renderer/src/utils/jianpuMeasureIndex.ts、jianpuPartCounter.ts | 页面范围、歌词行号和分声部小节计数 |
| desktop/src/renderer/src/composables/usePlayer.ts、usePlayerPiano.ts | 播放控制与音频资源生命周期 |
| desktop/src/renderer/src/utils/midiTimeline.ts | 曲目起音索引和播放位置 |
| desktop/src/renderer/src/components/PublicationPreview.vue | 最终 A4 谱面预览、小节点击区域和原位源码编辑 |
| desktop/src/renderer/src/components/JianpuPlayer.vue | MIDI 生成和播放 |
| desktop/src/renderer/src/utils/playerVolume.ts | 播放器音量曲线、补偿增益和输出限幅上限 |
| desktop/src/renderer/src/utils/batchRender.ts | 批量分页请求和渲染响应归一化 |
| desktop/src/renderer/src/utils/jianpuPageSections.ts | 分页标记、段落恢复和重排 |
| desktop/src/renderer/src/utils/recognitionHistory.ts | 识别批次历史快照 |

## 维护规则

1. 新增代码先确认是否属于现有职责，避免创建新的薄门面。
2. 删除文件前必须搜索生产、测试、动态注册和文档链接。
3. models/openapi.ts 是生成文件，不手工删字段；应从 Pydantic schema 改起再生成。
4. 功能替换时同步清除失去调用方的分支、类型、测试和资源。用户实际文件不参与代码清理。
5. 大文件优先按职责移动，行为稳定后再删除重复代码。
