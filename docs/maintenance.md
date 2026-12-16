# 功能维护与回归指南

[文档目录](README.md) · [代码导航](file-by-file.md) · [开发环境](development.md)

先确定要改变的用户行为，记录一份可复现的输入、操作和预期结果。按[分层规则](architecture.md)找到持有状态的模块，新增回归用例后再实施改动。修复完成后，用原始输入和相邻边界各验证一次。

## 按改动选择检查

先运行[统一检查](code-review.md)，再按下表补齐涉及真实应用、谱面、存储或外部工具的验证。

表中路径相对于主仓库。后端测试由 pytest 自动收集。桌面端的工具测试由 `pnpm test:utils` 收集，工作台、文件缓存与发布工具有独立命令。

| 变更 | 至少观察什么 | 回归入口 |
| --- | --- | --- |
| 分层、路由、上传 | 依赖方向、鉴权、上传限制和阻塞任务调度 | [架构](../tests/test_architecture.py)、[鉴权](../tests/test_api_auth.py)、[API 契约](../tests/test_api_routes_contracts.py) |
| 输入与识别 | 缺页、乱序完成、任务恢复和人工编辑保护 | [流水线](../tests/test_pipeline.py)、[识别协调](../desktop/scripts/test-recognition-coordination.mjs) |
| 简谱读写 | 分谱、跨页继承、连续小节号、输出再解析 | [分谱往返](../tests/test_multi_part_roundtrip.py)、[小节编号](../tests/test_jianpu_measure_numbering.py)、[编辑器行号](../desktop/scripts/test-jianpu-gutter.mjs) |
| 预览与小节修改 | 局部语法错误仍可定位，确认、保存和重开后邻近小节保持原位 | [容错](../tests/test_lenient_render.py)、[即时预览](../tests/test_live_preview.py)、[工作台](../desktop/scripts/workspace-smoke.mjs) |
| 历史与存储 | 正文和快照一起回滚，重排时段落随源页一起移动 | [历史原子保存](../tests/test_history_atomic_save.py)、[快照](../tests/test_history_snapshot.py)、[历史操作](../desktop/scripts/test-history-actions.mjs) |
| 试听与 MIDI | 反复、变速、拖动和停止。重叠声线分别结束 | [后端时间轴](../tests/test_playback_timeline.py)、[MIDI 定位](../desktop/scripts/test-midi-source-map.mjs) |
| 字形、间距或绘制 | SVG 属性和坐标、密集小节、多声部、歌词和跨页连接 | [渲染](../tests/test_render.py)、[出版布局](../tests/test_publication_layout.py)、[视觉检查](../tools/mark_review/README.md) |
| 文档 | 当前目录收录、相对链接、完整例谱和记号目录 | [文档检查](../tests/test_documentation.py)、[记号覆盖](../tests/test_performance_mark_render.py) |

### 多页历史与交互校验

1. 从历史侧栏打开含识别失败页的批次。分别记录页名列表、原图和诊断出现的时间。编辑正文后点击同批次另一页，确认保留草稿、排版与播放状态。检查网络请求，单纯切页不应重新保存批次或启动整谱校验。双击页名取消重命名后应回到原页。
2. 有分谱的批次缺少声部时，按页报告问题，保留分页边界和原始 UTF-16 选区。核对后续有效页的节拍、小节编号和歌词。参考[失败页回归](../tests/test_syntax_history_pages.py)。
3. 交互校验以 `editor_session_id` 隔离窗口。同一会话只执行一个任务，只保留最新待处理请求。过期请求返回 HTTP 409，断开连接后在下一个检查点退出。正式输出使用 `purpose=publication`，独立校验。参考[并发与取消测试](../tests/test_editor_validation_queue.py)及[请求复用测试](../desktop/scripts/test-syntax-diagnostic-selection.mjs)。

### 仅运行文档检查

在主仓库根目录使用 Git Bash。`test_documentation.py` 检查 Markdown 手册索引、相对链接的存在性与大小写、完整例谱的解析和诊断。`test_performance_mark_render.py` 同时核对记号 ID、写法、整小节支持和实际图元。

```bash
mkdir -p D:/tmp/score_trans/tests
base="$(mktemp -d D:/tmp/score_trans/tests/docs-XXXXXXXX)"
.venv/Scripts/python.exe -m pytest --basetemp="$base/run" tests/test_documentation.py tests/test_performance_mark_render.py
```

外部链接、产品文案、截图和第三方服务行为需要另行核对。新增命令时标明工作目录、依赖、输出位置及是否改变外部状态。

## 修改简谱语法

1. 先定义合法与非法样例，注明拍号、各音实际时值、反复顺序和应定位的字符。只实现当前写法。保留用户原始谱面，移除被替换的解析和写出分支。
2. 核对 [token 定义](../backend/score_trans/domain/notation/jianpu_tokens.py)、[解析入口](../backend/score_trans/domain/parse/jianpu_text.py)、[写出入口](../backend/score_trans/domain/write/jianpu_text.py)。检查正式导出、交互预览、容错试听和 MusicXML 往返。
3. 桌面端核对高亮、选区、移调、播放、小节计数和页码。更新[语法手册](jianpu-syntax.md)、[语法页面](../desktop/src/renderer/src/views/SyntaxView.vue)及中英文说明。演奏记号还需更新[目录](performance-marks.md)和对应示例。
4. 在独立官网同步 `src/data/manual/tables.ts`、`ManualSyntaxRef.vue`、中英文 `manual/pages/syntax-ref.ts`、演示和高亮。共用的分页样本在主仓库 `tests/fixtures/jianpu-pages.json` 与官网 `tests/jianpu-pages.json` 各有一份。
5. 在 [AI 提示词](../backend/score_trans/config/ai_prompt.yaml)中分别核对助手知识和视觉转写约束。检查按需注入的词条、普通与紧凑提示词、[提示词生成](../backend/score_trans/services/ai/core/prompts.py)和新会话实际内容。
6. 同步 QQ Bot 实际工作区的公开语法副本，查找功能说明、常见问题和指令中的过时示例。用相同问题核对实际回答。交付时区分代码修改、本地验证、官网发布和 Bot 同步状态。

## 修改排版

- 排版字段从 [请求模型](../backend/score_trans/models/render/layout.py)进入[渲染选项](../backend/score_trans/services/render/options.py)。核对初始设置、批次覆盖、预览和导出是否使用一致的单位与取值范围。
- 比较同一份乐谱在固定每行小节数和自动分行下的结果。检查首页标题、中间页跨行连线、最后一页留白及不同声部共享的小节边界。
- 修改局部绘制时，比较目标框之外的音符位置、原谱点击、高亮与保存后重开的版面。要能解释每处基线变化，再更新测试样本。
- 预览与正式导出分别验证。对于错误小节，测试其前后两小节与多声部中的其他声线。

[页面单位换算](../backend/score_trans/services/render/publication_style.py)和[场景写盘](../backend/score_trans/services/render/publication_files.py)承担不同工作。页面写盘使用已排好的场景。`layout_key` 只描述版面，桌面端复用结果还须核对正文、记谱选项和小节号模式。`measure_number_mode` 可以是 `all`、`row_start` 或 `none`。对照[出版样本](../tests/fixtures/publication/cases.json)检查每一页。

### 整体缩放的保存与验证

- 全局设置、批次覆盖和 A4 请求统一使用 `jianpu_content_scale_percent`，100 表示原出版坐标的 88%。默认版式键保留首段 `88`，其余比例使用 `s` 加整数，防止与原来的绝对倍率混淆。对照渲染时不要更新既有出版基线。
- 旧版用户设置和历史库的批次覆盖没有 `_score_scale_version`。设置库初始化时在同一事务内换算并标记。历史库只在读取时换算旧覆盖和对应版式键，不改已存正文、SVG 或批次记录。自定义倍率取最接近的整数百分比，原先按绝对尺寸保存的间距反算成新基础值，保留两位小数并受控件上限约束。
- 用 [缩放回归](../tests/test_layout_scale.py) 检查更新、重开和二次保存。仅在不再支持读取无标记的旧库、备份及其已保存版式键之后，才可移除 [换算代码](../backend/score_trans/dao/layout_scale.py)。

## 新增模型或后台任务

- [模型注册表](../backend/score_trans/services/ai/core/registry.py)管理视觉转写和助手提供方，[OCR 适配器](../backend/score_trans/services/ocr/providers/)单独处理文字。共用的[请求构造](../backend/score_trans/utils/openai_request.py)只放通用字段，模型专用参数、截断和异常留在适配器内。
- [任务模型](../backend/score_trans/models/tasks/schemas.py)用 `kind` 区分结果。状态更新可以合并，终态只提交一次。完成后迟到的进度不能让任务重新进入执行中。重连时按任务 ID 获取详情，避免重复提交。
- 前端长期连接共用 [SSE 读取器](../desktop/src/renderer/src/api/sse.ts)，检查分帧、主动取消、断线恢复与组件卸载。用[任务测试](../tests/test_tasks.py)和[转写文档测试](../tests/test_ai_document.py)覆盖成功、失败和重试。

## 代码与注释

Python 模块在文件开头概括职责，对外函数写出参数与返回类型。共享类型归入 `models`，计算规则保留在所属领域模块。桌面端按功能组织组合函数，申请资源的模块同时管理取消和释放。

注释说明读者从函数名推不出的约束，例如偏移量属于哪一页、编号从几开始、一次等待之后为什么仍要验证批次 ID。修复记录写进提交与回归用例，避免把阶段编号、个人目录或过期工单留在实现里。提交说明采用中文约定式格式，例如 `docs: 更新简谱连音组示例`。

## 变更完成前

按[开发环境](development.md)运行对应的检查。涉及请求模型时重新生成 OpenAPI 类型。删除入口时一并查找路由、调用方、旧测试、文案、依赖和文档引用。提交只包含本次修改，保留其他工作的文件与用户数据。

## MusicXML 实谱往返回归

`tests/test_musicxml_corpus.py` 默认运行仓库内的巴赫二部创意曲、卡农和绿袖子节选。节选来自本地识别结果，保留音符、声线、谱表和时值，去除了原图、标题和版面信息。BWV 772 的第 15 小节沿用前文每四分音符 12 个时间单位的声明。

可用 `SCORE_TRANS_ROUNDTRIP_CORPUS` 追加目录。测试递归读取其中的 `.musicxml` 文件，Windows 使用分号分隔目录。每份文件单独测试，路径无效或目录为空会报错。请只指向原始曲谱目录，避免将输出文件重复纳入测试。

```bash
SCORE_TRANS_ROUNDTRIP_CORPUS="D:/scores/musicxml" .venv/Scripts/python.exe -B -m pytest tests/test_musicxml_corpus.py -q --basetemp="D:/tmp/score_trans/tests/corpus-$(date +%s)-$$"
```

以保留声线并自动补 0 的方式转换，严格重新解析简谱。逐声部检查和弦成员、起拍和时值，并在反复展开后按四分音符计时，对比 MIDI 起音和结束事件的时点、音高与重数。失败时可在该用例的临时目录中检查 `source.mid`、`output.jianpu` 和 `after.mid`。真实曲谱库保留在本机。
