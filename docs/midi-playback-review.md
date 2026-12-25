# MIDI 播放与导出审查记录

[文档目录](README.md) · [和弦与中途转调审查记录](chord-harmony-review.md) · [复调识别审查记录](polyphony-review.md) · [试听、MIDI 与谱面定位](midi-playback.md)

审查范围：MIDI 生成与导出链路（`playback_timeline.py`、`midi_timeline.py`、`midi_writer.py`、`midi_ornaments.py`、`prepare_playback` 容错试听、`ExportActions`），以及桌面端基于 Tone.js 的实时试听与播放定位（`usePlayer.ts`、`useMidiPreview.ts`、`midiTimeline.ts`、`midiSourceMap.ts`、`JianpuPlayer.vue`）。

验证基线：分支 `codex/chord-harmony`，代码基线提交 `2430402f`。复核与记录日期：2026-12-23。调研方式为只读代码审查、后端导出实测、真实 FastAPI HTTP 接口复现与本地 Tone.js 源码核对，未修改任何代码或测试文件。

本文是上述历史基线的审查记录，不代表 `fix/review-issues` 后续提交中的剩余问题；当前行为以最新代码和回归测试为准。

严重程度：

- **P0**：数据不可恢复损坏或核心流程完全不可用。
- **P1**：常见输入导出或试听出明显错误的音乐（如页与页叠放、时值与速度整体错位）。
- **P2**：特定反复/容错条件下速度或节奏错误、局部错误导致试听整体失败，以及桌面发声层提前切音或残留发声。
- **P3**：导出 MIDI 文件元数据不完整，但不影响音符 tick 位置本身。

## 架构与已验证正常的基线

试听与正式导出共用后端 MIDI 生成：桌面试听请求 `POST /export/midi-text`（`playback_preview=True`）或 `POST /export/midi` 得到后端写出的 MIDI 文件，桌面用 `@tonejs/midi` 解析后由 Tone.js 的 `Sampler` 播放，并读取 MIDI marker 做文本/谱面定位。

以下行为已实测确认正常，修复时不应误改：

- **多页简谱文本 `export_midi_text` 正常**：带 `// @page` 与 `// @part` 的两页双声部文本经 `POST /export/midi-text` 导出为 2 条轨道，第 2 页音符从第 4 拍顺序接在第 1 页之后，音高与拍位正确。
- **常见反复展开顺序正确**：单小节 `|: ... :|`（访问序列 `[0,0]`）、连续两段反复（如 `[0,0,1,2,1,2,3]`）、无 `|:` 的裸 `:|`（从曲首或上一处 `||` 段落起反复）、跳房子 `{1.}`/`{2.}`/`*3` 与共享房子序列均与预期一致。
- **反复参数冲突返回 HTTP 400**：各分谱房子编号不一致或反复次数不一致时抛出 `ValueError`（如 `第 2 小节各声部的跳房子标记不一致`、`反复次数不一致`），经 `backend/score_trans/api/responses.py:65` 映射为 HTTP 400，不是未捕获的 500。
- **播放高亮文本区间精确**：`prepare_playback` 生成的 `PlaybackTextSource.event_ranges`（UTF-16 偏移）在包含 BOM、CRLF 换行、emoji 标题、多分谱/多页标记以及容错静音后的文本上，均能精确切回原文对应的音符 token。柱式和弦与连音组覆盖整个 token 是既有事件粒度设计。
- **桌面调速与跳转的 tick-bpm 数学自洽**：`scheduleNotes` 用未缩放初始 BPM 把秒映射为固定 Transport tick，Transport 自身 `bpm` 设为 `bpm * rate` 控制 tick 推进速率，缩放因子相互抵消；调速不改变音符的 tick 位置。本地 Tone `TransportEvent` 不保存“已触发”记忆，播放中回拖进度条重访刻度能够再次触发。
- **常规变速位置正确**：反复体内部的速度变化每遍重走时正确重现（如 `0→80, 4→100, 8→80, 12→100`）；反复结束后小节的显式变速落在正确的演奏拍位上（如 `|: w1 | w2 :| tempo=100 w3` 在第 16 拍变为 100）。
- **状态与竞态防护正常**：`stop()` 调用 `release()` 并归零，换曲/卸载通过 generation 拦截旧加载结果，正文 SHA-256 哈希失配或定位数据损坏时按文档关闭定位高亮。
- **既有测试基线通过**：后端 5 个播放/反复测试文件共 108 项通过（`test_playback_timeline.py`、`test_repeat_playback.py`、`test_playback_recovery.py`、`test_jianpu_repeats.py`、`test_convert_repeats.py`）；桌面 `test-midi-source-map.mjs`、`test-playback-navigation.mjs`、`test-player-limiter.mjs`、`test-player-volume.mjs`、`test-midi-preview.mjs`、`test-jianpu-playback-spans.mjs` 全部通过（合计 53 项）。

### 已声明的功能限制（按非缺陷处理，仅作记录）

- 固定音符力度、不按 staccato 缩短时值等音色模拟缺失：`docs/midi-playback.md` 已明确声明“演奏记号的视觉呈现也不保证有对应的音色模拟”。
- 嵌套反复回退：解析器给出 `diagnostic.nestedRepeat` 警告，`docs/jianpu-syntax.md:150` 已声明房子内嵌套反复起点按线性顺序处理（外圈未闭合等边界形态的回退细节与纯线性略有差异，属于已声明回退范围的限制）。

### 现有测试盲区

- 后端 MIDI 测试多基于单页单分谱或简谱文本来源，缺少“多个多声部 MusicXML 文件经 `ExportActions.export_midi` 合并导出”的用例。
- 缺少包含跳房子且房子内有 `tempo` 声明的反复 MIDI `set_tempo` 事件断言。
- 容错试听测试覆盖了非法 token 静音恢复，未覆盖 `&` 声线超拍、空声线、连续 `&` 等声线结构错误在 `playback_preview=True` 下的表现。
- 桌面测试在 `test-midi-preview.mjs` 中 mock 了整个 `player` 对象，未覆盖 `usePlayer.ts` 内部的 Tone 调度、暂停释放或 `createMidiTimeline` 多轨合并行为。

## 问题总览

| 编号 | 级别 | 问题 | 主要位置 |
| --- | --- | --- | --- |
| P1-1 | P1 | 多个多声部 MusicXML 文件导出/试听 MIDI 时，第 2 页从第 0 拍与第 1 页叠放并行播放，总时长缩成一页 | `exec/export/actions.py`、`services/export/midi_timeline.py`、`domain/playback/playback_timeline.py` |
| P1-2 | P1 | 多页 MusicXML 导出/试听 MIDI 不继承跨页 `DocumentState`，续页时值拉长、拍号与速度重置 | `exec/export/actions.py` |
| P2-1 | P2 | 跳房子 `{1.}` 内的速度变化经线性预计算串入被跳过的 `{2.}` 及后续段落 | `services/export/midi_timeline.py` |
| P2-2 | P2 | 试听容错对局部声线结构错误（超拍、空声线等）不静音该声线，而是整首试听失败抛错 | `services/export/notation.py`、`finish_measure.py`、`score_headers.py` |
| P2-3 | P2 | 桌面试听把所有轨/通道压进一个 `Tone.Sampler`，同音重叠互相提前切断长音 | `utils/midiTimeline.ts`、`composables/usePlayer.ts` |
| P2-4 | P2 | 桌面暂停与拖动跳转不释放已在发声的音符，残留声音继续响（源码路径确认，未在浏览器实测听音） | `composables/usePlayer.ts` |
| P3-1 | P3 | 导出 MIDI 只写初始 `time_signature`，不写中途拍号变化（音符 tick 不受影响） | `services/export/midi_writer.py` |

---

## P1-1 多个多声部 MusicXML 文件导出/试听 MIDI 时，第 2 页从第 0 拍叠放并行播放

### 文件位置

- `backend/score_trans/exec/export/actions.py:56-74`：`ExportActions._read_scores` 遍历 `musicxml_file_ids`，逐个 `self.converter.build_scores(path, target_key=req.target_key)` 后直接 `scores.extend(...)`（71～73 行），不区分每份文件的页号。每个独立文件解析出的 `JianpuScore` 都带默认 `page_index = 0` 与本文件内的 `part_index`、`part_count`。
- `backend/score_trans/exec/export/actions.py:76-82`：`export_midi` 直接把这个平铺列表交给 `export_midi_scores`。
- `backend/score_trans/services/export/midi_timeline.py:60-65`：`merge_scores_by_part` 调用 `score_parts(scores)` 并按组拼接 `measures`。
- `backend/score_trans/domain/playback/playback_timeline.py:11-20`：`score_parts` 只在全部 score 满足 `part_count == 1 and part_index == 0` 时返回 `[scores]`（顺序拼接分支，16～19 行）；多声部文件 `part_count != 1` 时落入 `aligned_parts(scores)`。
- `backend/score_trans/domain/score/part_alignment.py:275-283`：`aligned_parts` 按 `score.page_index` 分组（277～280 行）。所有页的 `page_index` 都是 0，于是不同页被当成**同一页的多个并列分谱**，各自分到不同槽位形成独立轨道。

### 端到端复现（真实 HTTP 接口）

已通过 FastAPI `TestClient` 走完整链路实测：`POST /files/upload` 上传两份 `.musicxml` → `POST /export/midi` 传入 `musicxml_file_ids`（与桌面 MusicXML 试听分支的请求完全一致），接口返回 **200 OK**。

输入内容（每页 4/4，各含 2 个分谱）：

| 文件 | Part A（四个四分音符） | Part B（一个全音符） |
| --- | --- | --- |
| `page1.musicxml`（第 1 页） | C5、D5、E5、F5（MIDI 72, 74, 76, 77） | C3（MIDI 48） |
| `page2.musicxml`（第 2 页） | G5、A5、B5、C6（MIDI 79, 81, 83, 84） | G3（MIDI 55） |

单文件分别用 `musicxml_to_scores` 解析均完全正确（每页 1 小节、4 拍）。

**实际导出 MIDI**（4 条轨道，PPQ = 480）：

| 轨道 | track_name | 音符（起点拍：音高，时长） | 最晚结束拍 |
| --- | --- | --- | --- |
| Track 0 | `Part A` | 0:C5(1), 1:D5(1), 2:E5(1), 3:F5(1) | 4.0 |
| Track 1 | `Part A`（第 2 页的 A） | 0:G5(1), 1:A5(1), 2:B5(1), 3:C6(1) | 4.0 |
| Track 2 | `Part B` | 0:C3(4) | 4.0 |
| Track 3 | `Part B`（第 2 页的 B） | 0:G3(4) | 4.0 |

逐拍同时发声结果：

```text
第 0 拍: 同时响 4 个音 -> ['C3', 'C5', 'G3', 'G5']
第 1 拍: 同时响 4 个音 -> ['A5', 'C3', 'D5', 'G3']
第 2 拍: 同时响 4 个音 -> ['B5', 'C3', 'E5', 'G3']
第 3 拍: 同时响 4 个音 -> ['C3', 'C6', 'F5', 'G3']
```

第 1 页和第 2 页全部混在一起同时响，总时长只有 4 拍。

### 两组对照实测

- **对照期望（相同两页内容放进单个 MusicXML、每分谱 2 小节，调 `POST /export/midi`）**：导出 **2 条轨道、总时长 8 拍**。Track 0 为 `0:C5, 1:D5, 2:E5, 3:F5, 4:G5, 5:A5, 6:B5, 7:C6`，Track 1 在拍 0 和拍 4 分别奏 `C3`、`G3` 全音符（每拍同时响 2 个音，完全正确）。
- **对照单分谱（每页只有 1 个分谱的两个 MusicXML 文件，调 `POST /export/midi`）**：导出 **1 条轨道、8 个音**，第 2 页音符从第 4 拍顺序开始（碰巧正常，因为命中 `score_parts` 的 `part_count == 1` 分支）。
- **内部状态核对**：`_read_scores` 返回的 4 个 `score` 的 `(part_name, page_index, part_index, part_count)` 为 `('Part A',0,0,2)`、`('Part B',0,1,2)`、`('Part A',0,0,2)`、`('Part B',0,1,2)`；`score_parts` 返回 4 个逻辑组，每组只有 1 个块且仅 1 个 measure。

### 可达入口与影响

- `POST /export/midi`（`musicxml_file_ids` 多文件导出 MIDI）。
- 桌面 MusicXML 试听分支：`useWorkspaceEditorState.ts:24-26` 的 `playbackMusicxmlFileIds` 正是把批次每一页的 `musicxmlFileId` 收集成数组；当 `jianpuText` 为空但已有 MusicXML 时，`useMidiPreview.ts:66-69` 调用 `exportApi.exportMidi({ musicxml_file_ids: [...] })`，直接命中本问题（多页钢琴/多声部谱在正文尚未生成或为空时试听会把多页叠在一起响）。
- 同一 `_read_scores` 也被 `export_musicxml`（`actions.py:98-99`）共用，多文件 MusicXML→MusicXML 导出同样缺少跨页状态与页号区分（本项未展开测 XML 输出细节）。

### 修复建议

- 在多文件合并时给每份文件分配递增的连续 `page_index`（赋给该页所有 score），让 `aligned_parts` 能区分不同页并按逻辑轨道跨页拼接；或直接复用 `convert_batch` / `PageBatch` 的按页继承与分谱对齐流程。
- 回归测试用两份各含 2 分谱的 MusicXML 调用 `export_midi`（及 HTTP `/export/midi`），断言导出轨道数为 2、第 2 页音符 tick 位于第 1 页之后（拍 4～7），各分谱音高序列正确。

### 留存的可重跑复现材料

本机临时目录（非仓库文件，清理系统临时目录后会消失）：系统临时目录下的 `opencode/midi-p1-1-repro/`，包含：

- `actual_2pages_2parts.mid`（实际错误产物，可直接试听）、`expected_single_file.mid`（正确效果对照）、`control_single_part_2files.mid`（单分谱对照）；
- `page1.musicxml`、`page2.musicxml`、`expected_combined_onefile.musicxml`；
- `reproduce_p1_1.py`（独立复现脚本，自带隔离的临时 `UploadService` 目录，不写正式数据目录）。重跑命令（仓库根目录执行）：

```bash
.venv/Scripts/python.exe "<临时目录>/opencode/midi-p1-1-repro/reproduce_p1_1.py"
```

---

## P1-2 多页 MusicXML 导出/试听 MIDI 不继承跨页 `DocumentState`

### 文件位置

- `backend/score_trans/exec/export/actions.py:71-73`：每页独立调用 `self.converter.build_scores(path, target_key=req.target_key)`，没有传 `document_state`；`MusicXmlConverter.build_scores` 的 `document_state` 默认为 `None`，每次调用都会新建默认 `DocumentState`。
- 对照 `backend/score_trans/services/jianpu/conversion.py`：批量简谱转换按页传递同一个 `DocumentState` 以继承调号、拍号、`divisions` 与速度（如 `conversion.py:64`、`conversion.py:84` 处的用法），MIDI 多文件路径漏掉了这一步。

### 触发输入与实测结果

- 第 1 页 MusicXML：`divisions=2`、`3/4`、`<key><fifths>1</fifths></key>`（G 调）、`<sound tempo="100"/>`，3 个四分音符 `G4 A4 B4`（各 `<duration>2</duration>`）。
- 第 2 页 MusicXML：续小节 `number="2"` **省略 `<attributes>`**（在完整乐曲中应继承前页 3/4、`divisions=2`、速度 100），含 3 个 `<duration>2</duration>` 的音符 `C5 D5 E5`。
- 通过 `ExportActions.export_midi`（`musicxml_file_ids=[id1, id2]`、`target_key='auto'`）实测导出 MIDI：
  - 音符起点拍位为 **`(0,G4), (1,A4), (2,B4), (3,C5), (5,D5), (7,E5)`**：第 2 页每个四分音符被按重置后的默认 `divisions` 算成了 **2 拍长**（间隔 3→5→7，而不是 3→4→5）；
  - `set_tempo` 除 tick 0 的 100 BPM 外，在 **tick 1440（第 3 拍处）多出 120 BPM**（第 2 页未声明速度，新 `DocumentState` 用默认速度 120 覆盖了 100）。
- 对照：若用同一个共享 `DocumentState()` 依次调用 `musicxml_to_scores` 再导出 MIDI，拍点正确为 `0, 1, 2, 3, 4, 5` 拍。

### 影响与修复建议

- 当多页 MusicXML 的续页首小节省略 `<attributes>`（分页导出或合谱切分文件常见形态）时，续页音符时值、拍号与速度整体错误。
- 修复：在 `_read_scores` 中为整批文件创建共享的 `DocumentState()` 并逐页传给 `build_scores(..., document_state=state)`（按 `conversion.py` 的方式处理已编辑文本页对该状态的推进），并与 P1-1 一起做跨页轨道合并。
- 回归测试覆盖续页省略 `<key>/<time>/<divisions>/<sound tempo>` 时的 MIDI 拍点与 `set_tempo` 序列。

---

## P2-1 跳房子 `{1.}` 内的速度变化串入被跳过的 `{2.}` 及后续段落

### 文件位置

- `backend/score_trans/services/export/midi_timeline.py:140-145`：按**谱面线性顺序**遍历 `cells`，从 `cell[0].tempo` 累积生成 `source_tempos`（遇到无显式声明的小节沿用上一个小节的值）。
- 第 157～161 行：在循环 `visits` 时执行 `bpm = source_tempos[visit.source_index]`，若 `bpm != current_bpm` 就在该演奏位置写 `set_tempo`。
- 根因：不同演奏遍访问的小节子集不同。第 2 遍跳过 `{1.}` 直接从反复体进入 `{2.}`，但 `source_tempos` 中 `{2.}` 的值是**线性预计算时从 `{1.}` 继承**的速度，并不反映“本遍未经过 `{1.}`”。
- `measure.tempo_declared` 本可区分显式声明与继承值（MusicXML 下 `{1.}` 为 `True`，`{2.}` 为 `False`），这里未使用。

### 实测结果

用合法 MusicXML（`<ending>` 均按 XSD 放在 `<barline>` 内）构造：

- 第 1 小节 `tempo=80` 且 `|:`，全音符 C4；
- 第 2 小节 `{1.}` 内含 `tempo=60` 和 `:|`，全音符 D4；
- 第 3 小节 `{2.}` **不写速度变化**，全音符 E4；
- 第 4 小节**不写速度变化**，全音符 F4。

解析后 4 个小节的 `tempo` 依次为 `80, 60, 60, 60`（后两者 `tempo_declared=False`，线性继承了 `{1.}` 的 60），反复访问序列正确（C4、D4、C4、E4、F4 五个音符），但导出 MIDI 的 `set_tempo` 为：

```text
[(拍 0, 80 BPM), (拍 4, 60 BPM), (拍 8, 80 BPM), (拍 12, 60 BPM)]
```

- 第 2 遍第 1 小节在拍 8 正确回到 80 BPM；
- 拍 12 进入 `{2.}` 时又变成了 **60 BPM**（本应保持第 2 遍反复体的 80 BPM），后续第 4 小节也跟着保持 60。

简谱文本写 `tempo=` 声明时同样复现（文本 `tempo=` 解析出的 `tempo_declared` 也为 `False`）。

### 影响与修复建议

- 乐曲在第一房子末尾有 ritardando 或变速、第二房子没有重新标速度时，第二遍会错误地带着第一房子的速度进入第二房子和后续段落，直到下一个显式变速才恢复。
- 修复：改为沿 `visits` 的实际演奏顺序维护 `current_bpm` 状态机——只有当前访问的小节**显式声明了速度变化**时才更新速度并写 `set_tempo`；为此需要让文本 `tempo=` 也保留“显式声明”标记，与继承来的 `measure.tempo` 区分开。
- 回归测试断言上述例子的 `set_tempo` 中**不包含**拍 12 的 60 BPM，且第二房子后续段落保持 80 BPM。

---

## P2-2 试听容错对局部声线结构错误不静音该声线，整首试听失败

### 文件位置与手册承诺

- `docs/midi-playback.md:27` 声明：“有可恢复局部错误时，当前小节的错误声线静音，其他合法声线继续演奏。响应中的 `muted_lanes` 说明受影响的位置。”
- `backend/score_trans/services/export/notation.py:55-66`（`_playback_parts`）：严格解析抛 `JianpuValidationError` 后，在 `playback_preview=True` 下改调 `parse_jianpu_parts(..., recover_playback=True)`（61～63 行）；但第二次解析若继续抛出 `JianpuSyntaxError` 没有捕获，会直接外抛导致试听生成失败。
- 以下局部声线检查在恢复模式下依然**无条件 `raise`**，未走 `mute_playback_lane` 分支：
  - `backend/score_trans/domain/parse/measures/finish_measure.py:82-92`：`laneOverflow`（声线超拍）；
  - `finish_measure.py:164-169`：`emptyLane`（`&` 后声线为空）；
  - `backend/score_trans/domain/parse/document/score_headers.py:69-80`：`graceVoice`（倚音后接 `&`）、`laneFirst`（小节首 `&`）、`laneRepeated`（连续 `&`）。

### 实测对照（均通过 `prepare_playback`，`playback_preview=True`）

测试输入均另含一个完全合法的小节 `5 6 7 1 |`：

| 第 1 小节输入 | 实测结果 |
| --- | --- |
| `1 2 3 4 & 5 xyz 7 1 |`（第 2 声线非法 token） | **恢复成功**：`muted=[(1,1,1,2)]` 只静音第 2 声线，第 1 声线 4 音和下一小节全部保留 |
| `1 xyz 3 |`（第 1 声线非法 token） | **恢复成功**：静音该处第 1 声线，下一小节 3 音全部保留 |
| `1 2 3 4 & w1 q2 q3 q4 |`（第 2 声线超拍） | **失败抛 `JianpuSyntaxError`**：`第 2 声线超拍：实际 11/2，小节时值 4...` |
| `1 2 & & 3 4 |`（连续 `&`） | **失败抛 `JianpuSyntaxError`**：`声线分隔符 & 不能连续出现，每条声线至少一个事件` |
| `1 2 & |`（空第 2 声线） | **失败抛 `JianpuSyntaxError`**：`声线分隔符 & 之后的第 2 声线不能为空` |
| `& 1 2 3 4 |`（行首 `&`） | **失败抛 `JianpuSyntaxError`**：`声线分隔符 & 不能出现在小节开头...` |

### 影响与修复建议

- 用户刚敲下 `&` 想加一条声线，或某声线时值多写了一拍时，点击试听直接报“语法错误无法生成试听”，正确声线和其他小节也完全听不到；同样属于局部声线错误，非法 token 能静音恢复而 `&` 结构/超拍不能，行为不一致。
- 修复：在 `playback` 恢复模式下让 `laneOverflow`、`emptyLane` 等局部声线错误参照 `_check_full_rests` 的恢复分支（记录诊断并 `mute_playback_lane`），保留其他声线与小节；对 `&` 分隔本身残缺的情况回退到可可靠恢复的粒度。
- 回归测试对以上 6 种输入逐一断言：要么按局部静音恢复并返回非空 `muted_lanes`（此时应恢复成功），要么属于文档明确列出的“不可可靠恢复”范围且文档同步说明，不能与当前恢复逻辑自相矛盾。

---

## P2-3 桌面试听把所有轨/通道压进一个 `Tone.Sampler`，同音重叠互相切断

### 文件位置与源码依据

- `desktop/src/renderer/src/utils/midiTimeline.ts:24-32`：`createMidiTimeline` 用 `midi.tracks.flatMap(...)` 把所有轨合并成一个数组，只保留 `tick, time, duration, name, velocity`（26～32 行），丢弃了 `channel` 与轨道身份。
- `desktop/src/renderer/src/composables/usePlayer.ts:106-113`：所有音符都通过同一个 `piano.value`（一个 `Tone.Sampler`）调用 `triggerAttackRelease`。
- 本地安装的 Tone.js 源码 `desktop/node_modules/tone/build/esm/instrument/Sampler.js:152-167`：`triggerRelease` 对 `_activeSources.get(midi)` 执行 **`sources.forEach(source => source.stop(time))`，并把该音高数组清空**——一次释放会停掉该音高所有正在发声的 source。
- 后端原本特意避免同音互切：`backend/score_trans/domain/playback/midi_ornaments.py` 与 `backend/score_trans/services/export/midi_writer.py` 把倚音放到 `_MIDI_GRACE_CHANNEL = 1` 的独立轨道，注释写明是“so even an identical pitch can overlap”。

### 实测与推导依据

- 常规文本即可产生同音重叠，如 `1=C\n4/4\nw1 & 1 1 1 1 |\n`（声线 1 全音符 C4 持续 4 拍，声线 2 四个四分音符 C4）。
  - 导出 MIDI 实测在 channel 0、track 0 上出现重叠的 `note_on`：第 0 拍两个 `note_on 60`，第 1、2、3 拍各有 `note_off 60` + `note_on 60`（第 4 拍两个 `note_off`）。声线 1 的 4 拍长音在 MIDI 里原本应持续到拍 4。
- 用桌面真实的 `createMidiTimeline` 加载含两轨同音重叠的 mock MIDI（Node 实测）：输出 `timeline.notes` 成为同一数组中交叠的多个 `name: 'C4'` 条目（一条 `duration=2.0`、其余 `duration=0.5`），不带任何轨/通道区分。
- 按 `Sampler.js` 的 `_activeSources` 算法逐行模拟：对 `C4` 先推入两个 source，再调用一次 `triggerRelease` 后，未停止的 source 数为 **0**（2 秒的 C4 被 0.5 秒的 C4 的释放一起停掉了）。

### 影响与验证边界

- 两声部交汇到同音（钢琴/合唱常见）或倚音与主音同音时，短音的释放会把长声部持续音提前切断，听起来长音断掉或发颤，后端用 channel 1 隔离同音重叠的设计在桌面试听中被抵消。
- 验证边界：上述 `createMidiTimeline` 输出与后端 MIDI 事件为实际运行实测，全停行为由已安装 Tone.js 源码确定并由算法模拟复核；尚未在真实浏览器 AudioContext 中试听录音，但代码路径无分支可避免。
- 另注：正式导出的 `.mid` 主音也全部在 channel 0，外部合成器若不对同 channel 同音做 voice 计数，同样可能互切。

### 修复建议

- 按 MIDI 轨或 channel 分配多个 `Tone.Sampler`（或池化），让不同声线/倚音轨各自独立释放；或者不使用按音高全局释放的 `Sampler.triggerAttackRelease`，改为自行持有每个 `note_on` 对应的 source 句柄并在其结束时间只释放该句柄。
- `timeline.notes` 保留 `trackIndex`/`channel` 信息；增加桌面单测：长 C4 与短 C4 重叠时，短 C4 到点释放后长 C4 对应 source 仍处于未停止状态。

---

## P2-4 桌面暂停和拖动跳转不释放已在发声的音符，残留声音继续响

> 验证边界：本项依据已安装 Tone.js 源码的确定调用路径推导确认，未在真实浏览器 AudioContext 中实测听音。按手册建议，修复后应在桌面程序里实听确认。

### 文件位置与源码路径

- `desktop/src/renderer/src/composables/usePlayer.ts:107-113`：Transport 回调里调用 `sampler.triggerAttackRelease(note.name, note.duration / rate.value, time, ...)`。
- `desktop/node_modules/tone/build/esm/instrument/Sampler.js:200-212`：`triggerAttackRelease` 在回调执行的瞬间就调用 `this.triggerRelease(note, computedTime + this.toSeconds(duration))`，进而执行 `source.stop(time)`——**停止时间被提前写死在 Web Audio 音频时钟上，不随 Transport 暂停而暂停**。
- `usePlayer.ts:148-152`：`pause()` 只执行 `Tone.getTransport().pause()`、`isPlaying.value = false`、`stopPositionTracking()`，**没有调用 `release()`**（对比 `stop()` 第 154～157 行明确调用 `release()`，而 `release()` 调用 `piano.value?.releaseAll()`）。
- `usePlayer.ts:195-205`：`setNominalPosition`（被 `seekTo`/`seekToTime` 即进度条拖动调用）只修改 `transport.ticks`、更新 `currentTime` 与高亮，同样**不释放旧位置已在发声的音符**。

### 推导触发场景

- 播放长音符、全音符延音或慢速（0.5x）演奏时点**暂停**：Transport 不再派发后续音符，进度条和高亮停在暂停处，`isPlaying=false`；但已经触发的那批音符会在 Web Audio 时钟上继续发声直到原定停止时间（在钢琴采样自然衰减与 release 包络下，听感像延音踏板被踩住数秒）。
- 在暂停或播放中**拖动进度条**到其他位置继续播放：跳转前已经触发但未结束的音符不会被切断，会盖在新位置的音符上同时发声。

### 修复建议

- 在 `pause()` 与 `setNominalPosition` 中调用 `release()`（或对活跃 source 做短释放包络以防爆音）。
- 若希望恢复暂停时接着演奏尚未结束的长音，可在恢复时根据当前位置重新触发仍处于发音区间的音符；若采用“暂停即静音”，行为也更明确一致。
- 补 `usePlayer` 本体的 mock Tone 单测（现有 `test-midi-preview.mjs` mock 了整个 player），断言 `pause` 和 `seekTo` 调用了 sampler 的 `releaseAll`。

---

## P3-1 导出 MIDI 只写初始 `time_signature`，不写中途拍号变化

### 文件位置与实测结果

- `backend/score_trans/services/export/midi_writer.py:123-135`：`_first_track_metadata` 只在 tick 0 写一次 `time_signature`（`clocks_per_click=24` 固定）。
- `backend/score_trans/services/export/midi_timeline.py`：`MidiTimeline` 只有 `tempo_changes`，没有收集拍号变化。

实测对 `1=C\n4/4\nw1 |\n3/4\nw2 |\n`（第 2 小节解析为 3/4）导出 MIDI：`time_signature` 元事件只有 `(tick 0, numerator=4, denominator=4)` 一条。音符 tick 位置本身正确，不受 `time_signature` 元事件影响，因此纯试听节奏间隔正常。

### 影响与修复建议

- 导出的 `.mid` 在 DAW 或打谱软件中重新打开时，第 2 小节仍按 4/4 显示小节网格。属导出文件结构完整性问题，定 P3。
- 在 `build_timeline` 沿 `visits` 维护拍号状态（与修正后的变速状态机同理，避免重复遍中已跳过分支污染），将 `(tick, numerator, denominator)` 变化写入 `MidiTimeline` 并在 `_first_track_metadata` 对应 tick 输出 `time_signature`。补拍号变化 MIDI meta 测试。

---

## 关联记录与建议修复顺序

- 与播放节奏相关的“弱起/不完全小节被当作整拍小节导致下一小节起音后移”已在 [复调识别审查记录](polyphony-review.md) 的 P2-4 中详细记录（单声部弱起同样复现），不在本文重复展开。

建议顺序：

1. **P1-1 + P1-2**：一起重构 `ExportActions._read_scores` 的跨页合并，同时处理递增 `page_index`、轨道跨页拼接与共享 `DocumentState` 继承，覆盖 `/export/midi` 与桌面 MusicXML 试听分支。
2. **P2-1**：`build_timeline` 变速改为沿 `visits` 显式声明驱动的状态机。
3. **P2-2**：补齐 `playback` 恢复模式下局部声线结构错误的静音恢复。
4. **P2-3 + P2-4**：桌面发声层同音重叠保护（多实例或独立 source 句柄）以及 `pause`/跳转时的 `release`。
5. **P3-1**：补中途拍号 `time_signature` 元事件。
