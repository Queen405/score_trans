# 按功能查找代码

[文档目录](README.md) · [MVC 架构](architecture.md) · [维护与回归](maintenance.md)

选择最接近问题的操作，从入口跟到实际负责计算或存储的模块。链接指向仓库中的源文件或目录。完整 HTTP 参数以当前后端生成的 OpenAPI 为准。

## 应用启动与接口

| 操作 | 从哪里开始 | 继续追踪 |
| --- | --- | --- |
| 开窗口与退出 | [主进程](../desktop/src/main/index.ts) | [关闭协调](../desktop/src/main/closeCoordinator.ts)、[导航与保存确认](../desktop/src/renderer/src/composables/app/useAppNavigation.ts) |
| 启动本地后端 | [BackendProcess](../desktop/src/main/backend.ts) | [应用工厂](../backend/score_trans/api/app.py)、[鉴权](../backend/score_trans/api/auth.py)、[请求大小](../backend/score_trans/api/request_limits.py) |
| 新增进程能力 | [IPC 契约](../desktop/src/shared/ipc.ts) | [预加载层](../desktop/src/preload/index.ts)、[主进程目录](../desktop/src/main/) |
| 修改 HTTP 契约 | [路由](../backend/score_trans/api/)、[模型](../backend/score_trans/models/) | [导出脚本](../scripts/export_openapi.py)、[桌面类型](../desktop/src/renderer/src/models/)、[请求封装](../desktop/src/renderer/src/api/) |
| 查依赖创建位置 | [请求依赖](../backend/score_trans/api/dependencies.py) | [服务组装](../backend/score_trans/exec/composition.py) |

## 原谱、识别与转换

| 操作 | 入口 | 核心实现 |
| --- | --- | --- |
| 上传、旋转、PDF 拆页 | [上传控制](../desktop/src/renderer/src/composables/useFileUpload.ts) | [文件操作](../backend/score_trans/exec/files/actions.py)、[文件注册](../backend/score_trans/services/files/upload_service.py) |
| 识别和恢复任务 | [识别控制](../desktop/src/renderer/src/composables/useRecognition.ts) | [等待与补查](../desktop/src/renderer/src/composables/taskSession.ts)、[后台任务](../backend/score_trans/exec/tasks/)、[事件编码](../backend/score_trans/api/streams.py)、[任务数据](../backend/score_trans/dao/tasks/) |
| 识别后生成简谱 | [任务提交](../backend/score_trans/exec/pipeline/actions.py) | [执行步骤](../backend/score_trans/exec/pipeline/recognition.py)、[识别服务](../backend/score_trans/services/recognize/)、[OCR](../backend/score_trans/services/ocr/) |
| 单页多乐章 | [乐章文件](../backend/score_trans/services/recognize/movements.py) | [谱表几何](../backend/score_trans/domain/omr/systems.py)、[合并](../backend/score_trans/domain/omr/movements.py)、[时值与编号](../backend/score_trans/domain/omr/measures.py)、[乐器声明](../backend/score_trans/domain/omr/instruments.py)、[左右手](../backend/score_trans/domain/omr/staff_pair.py)、[校正定位](../backend/score_trans/domain/omr/locations.py) |
| 跨页分谱 | [分谱对应和静默小节](../backend/score_trans/domain/score/part_alignment.py) | [演奏时间轴](../backend/score_trans/domain/playback/playback_timeline.py)、[增减声部回归](../tests/test_part_alignment.py)、[乐章合并](../tests/test_omr_movements.py)、[误拆恢复](../tests/test_omr_systems.py)、[原谱校正定位](../tests/test_omr_locations.py) |
| 多页转换 | [识别结果](../desktop/src/renderer/src/composables/useRecognitionResults.ts) | [转换动作](../backend/score_trans/exec/convert/)、[正文生成](../backend/score_trans/services/jianpu/) |
| MusicXML 输入 | [文件解码](../backend/score_trans/services/files/musicxml.py) | [解析入口](../backend/score_trans/domain/parse/musicxml.py)、[事件](../backend/score_trans/domain/parse/xml/events.py)、[连音比例](../backend/score_trans/domain/parse/xml/tuplets.py)、[倚音](../backend/score_trans/domain/parse/xml/grace.py) |
| 原谱校正 | [校正交互](../desktop/src/renderer/src/composables/useMarkerCorrection.ts) | [实体与修改](../backend/score_trans/services/correct/)、[连音成员](../backend/score_trans/services/correct/tuplet_members.py)、[时值校正](../backend/score_trans/services/correct/edit_tuplet.py) |
| 模型服务 | [AI 校对](../backend/score_trans/services/ai/measure_review.py)、[助手](../backend/score_trans/services/ai/chat_service.py) | [服务适配器](../backend/score_trans/services/ai/providers/)、[提示词](../backend/score_trans/config/ai_prompt.yaml)、[语法上下文](../backend/score_trans/services/ai/syntax_context.py) |
| 批量转写 | [提交与重试](../desktop/src/renderer/src/composables/useBatchTranscription.ts) | [批次准备](../desktop/src/renderer/src/composables/recognition/prepareTranscription.ts)、[单页转换](../desktop/src/renderer/src/composables/recognition/transcriptionPage.ts)、[提交检查](../desktop/src/renderer/src/composables/recognition/commitTranscription.ts) |
| 纠错与声部时值 | [局部编辑](../backend/score_trans/services/correct/rhythm_timeline.py) | [起音对齐](../backend/score_trans/domain/score/rhythm_alignment.py)、[游标重建](../backend/score_trans/domain/score/rhythm_cursor.py)、[演奏记号映射](../backend/score_trans/domain/omr/marks.py) |

## 简谱、编辑与显示

| 操作 | 入口 | 核心实现 |
| --- | --- | --- |
| 正文解析 | [读取分谱](../backend/score_trans/domain/parse/jianpu_text.py) | [分谱范围](../backend/score_trans/domain/parse/document/part_sections.py)、[词法](../backend/score_trans/domain/parse/document/lexer.py)、[小节游标](../backend/score_trans/domain/parse/measures/measure_cursor.py) |
| 构建与恢复小节 | [构建乐谱](../backend/score_trans/domain/parse/score_builder.py) | [状态](../backend/score_trans/domain/parse/score_state.py)、[添加事件](../backend/score_trans/domain/parse/measures/append_event.py)、[提交小节](../backend/score_trans/domain/parse/measures/finish_measure.py)、[错误恢复](../backend/score_trans/domain/parse/measures/recovery.py) |
| 写出简谱和来源 | [写出入口](../backend/score_trans/domain/write/jianpu_text.py) | [声线与声明](../backend/score_trans/domain/write/jianpu/emission_lanes.py)、[正文](../backend/score_trans/domain/write/jianpu/notation_body.py)、[歌词](../backend/score_trans/domain/write/jianpu/lyric_text.py)、[锚点](../backend/score_trans/domain/write/jianpu/text_anchors.py) |
| 修改编辑器 | [简谱编辑器](../desktop/src/renderer/src/components/JianpuEditor.vue) | [输入、选区与视口](../desktop/src/renderer/src/composables/editor/)、[小节索引](../desktop/src/renderer/src/utils/jianpuMeasureIndex.ts)、[声部计数](../desktop/src/renderer/src/utils/jianpuPartCounter.ts) |
| 跨页定位 | [工作台导航](../desktop/src/renderer/src/composables/useWorkspaceNavigation.ts) | [原谱映射](../desktop/src/renderer/src/composables/useSourceMarkers.ts)、[图像与高亮](../desktop/src/renderer/src/composables/preview/) |
| 局部编辑 | [出版预览](../desktop/src/renderer/src/components/PublicationPreview.vue) | [编辑会话](../desktop/src/renderer/src/composables/useMeasureEditor.ts)、[修改记录](../desktop/src/renderer/src/composables/useMeasureJournal.ts)、[绘制](../desktop/src/renderer/src/composables/useMeasureDrawing.ts) |
| 设置、搜索与版式 | [设置页](../desktop/src/renderer/src/views/SettingsView.vue)、[双语目录](../desktop/src/renderer/src/components/settings/settingsCatalog.ts)、[撤销与搜索](../desktop/src/renderer/src/components/settings/useSettingsBrowser.ts)、[版式例谱](../desktop/src/renderer/src/components/settings/SettingsLayoutPreview.vue) |
| 实时语法例谱 | [章节与示例](../desktop/src/renderer/src/views/syntax/catalog.ts)、[条目检索](../desktop/src/renderer/src/views/syntax/guide.ts)、[例谱绘制](../desktop/src/renderer/src/views/syntax/GuideExample.vue)、[独立试听](../desktop/src/renderer/src/views/syntax/useExampleAudio.ts) |
| 消息与日志 | [后端消息](../backend/score_trans/models/common/messages.py)、[双语词条](../desktop/src/renderer/src/i18n/messages.json)、[界面格式化](../desktop/src/renderer/src/i18n/index.ts)、[详情](../desktop/src/renderer/src/components/MessageDetails.vue) |
| 语法诊断与帮助 | [诊断入口](../backend/score_trans/domain/parse/validation/diagnostics.py) | [帮助视图](../desktop/src/renderer/src/views/SyntaxView.vue)、[搜索与定位](../desktop/src/renderer/src/views/syntax/) |
| 编辑校验与取消 | [桌面校验状态](../desktop/src/renderer/src/stores/syntaxDiagnostics.ts) | [会话调度](../backend/score_trans/services/syntax/editor_queue.py)、[解析缓存](../backend/score_trans/domain/parse/validation/validation_session.py)、[局部错误掩码](../backend/score_trans/domain/parse/validation/diagnostic_mask.py) |

## 排版、播放与导出

| 要查的行为 | 实现 |
| --- | --- |
| 即时预览、批次排版 | [渲染动作](../backend/score_trans/exec/render/actions.py)、[分谱解析](../backend/score_trans/domain/parse/preview/live_jianpu.py)、[光标定位与预览范围](../backend/score_trans/domain/parse/preview/live_measure.py)、[批次编排](../backend/score_trans/services/render/batch.py) |
| 页面规划与增量绘制 | [渲染入口](../backend/score_trans/services/render/engraving/renderer.py)、[文档规划](../backend/score_trans/services/render/engraving/document_layout.py)、[页面](../backend/score_trans/services/render/engraving/page_render.py)、[行游标](../backend/score_trans/services/render/engraving/row_render.py) |
| 音符碰撞与连音伸展 | [最小与自然间距](../backend/score_trans/services/render/engraving/spacing.py)、[约束求解](../backend/score_trans/services/render/engraving/spacing_constraints.py)、[和弦与变音](../backend/score_trans/services/render/engraving/pitch_layout.py) |
| 声部与文字 | [声线](../backend/score_trans/services/render/engraving/staff_lanes.py)、[标注](../backend/score_trans/services/render/engraving/staff_annotations.py)、[歌词基线](../backend/score_trans/services/render/engraving/measure_text.py) |
| 整小节与多小节休止 | [小节合并](../backend/score_trans/services/render/engraving/measure_columns.py)、[可用宽度](../backend/score_trans/services/render/engraving/measure_frame.py)、[横杠与计数](../backend/score_trans/services/render/engraving/rest_bar.py) |
| 绘制与来源属性 | [系统行](../backend/score_trans/services/render/engraving/draw_system.py)、[小节](../backend/score_trans/services/render/engraving/draw_measure.py)、[音符](../backend/score_trans/services/render/engraving/draw_event.py)、[连线](../backend/score_trans/services/render/engraving/spanners.py) |
| 试听与导出 | [工作台导出](../desktop/src/renderer/src/composables/useScoreExport.ts)、[MIDI 加载](../desktop/src/renderer/src/composables/useMidiPreview.ts)、[播放器](../desktop/src/renderer/src/composables/usePlayer.ts)、[音源](../desktop/src/renderer/src/composables/usePlayerPiano.ts)、[MIDI 与页面输出](../backend/score_trans/services/export/) |

## 历史、设置与发布

| 操作 | 实现 |
| --- | --- |
| 保存和恢复批次 | [保存协调](../desktop/src/renderer/src/composables/persistence/coordinator.ts)、[快照](../desktop/src/renderer/src/composables/persistence/batchSnapshot.ts)、[保存回执](../desktop/src/renderer/src/composables/persistence/applyBatch.ts)、[历史浏览](../desktop/src/renderer/src/composables/useHistoryBrowser.ts)、[历史动作](../backend/score_trans/exec/history/actions.py) |
| 历史侧栏切页 | [批次内选页与跨批恢复](../desktop/src/renderer/src/composables/useHistoryPageSelection.ts)、[当前源页附件](../desktop/src/renderer/src/composables/useRestoredFiles.ts) |
| 历史事务 | [事务入口](../backend/score_trans/dao/history/history_dao.py)、[查询](../backend/score_trans/dao/history/queries.py)、[批次](../backend/score_trans/dao/history/batch_writes.py)、[页面](../backend/score_trans/dao/history/page_writes.py)、[快照](../backend/score_trans/dao/history/snapshots.py)、[重排](../backend/score_trans/dao/history/reorder.py) |
| 设置和目录 | [设置状态](../desktop/src/renderer/src/stores/settings.ts)、[桌面目录](../desktop/src/main/storage.ts)、[服务数据目录](../backend/score_trans/config/paths.py)、[切换目录](../backend/score_trans/services/storage/relocation.py) |
| 构建与更新 | [资源构建](../build-app.py)、[打包配置](../desktop/electron-builder.yml)、[发布程序](../tools/release.py)、[更新检查](../desktop/src/main/updater.ts) |
