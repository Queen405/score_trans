# 复调识别审查记录

[文档目录](README.md) · [和弦与中途转调审查记录](chord-harmony-review.md) · [简谱文本语法](jianpu-syntax.md) · [审查与自动检查](code-review.md)

审查范围：复调识别全链路，包括 MusicXML / OMR 多声线解析、复调检测、`auto` / `preserve` / `flatten` 三种声线处理模式、简谱文本生成与重解析、歌词与连线归属、排版渲染及 MusicXML / MIDI 导出。

验证基线：分支 `codex/chord-harmony`，代码基线提交 `2430402f`，复核日期 2026-12-23。调研方式为只读代码审查与本地复现脚本，未修改任何代码或测试文件（工作区原有的审查记录文档改动保持原样）。

本文是上述历史基线的审查记录，不代表 `fix/review-issues` 后续提交中的剩余问题；当前行为以最新代码和回归测试为准。

严重程度：

- **P0**：数据不可恢复损坏或核心流程完全不可用。
- **P1**：常见复调输入在识别后生成错误或非法文本、静默改变音高/拍位，或直接阻断发布与导出。
- **P2**：特定输入或特定模式下声部结构、歌词/连线归属、导出结构出错，或模式契约与实现不一致。
- **P3**：当前主流程未直接触发的潜在接口隐患或健壮性问题。

## 已验证正常的复调基线

为避免误伤正常实现，以下路径已通过只读实测确认正常：

- **干净的单谱表 3 声部进行**：构造两个完整 4/4 小节，voice 1/2/3 错落休止进入、节奏独立（含休止符与多拍音符）。`auto`（输出 `&` 声线）与 `preserve`（拆成 3 行 `// @part`）均满足：
  - 严格解析通过，`measure.validation_errors` 为空；
  - 重解析后的 MIDI `note_on` / `note_off` 拍点与音高边集合与原模型完全一致；
  - 文本导出 MusicXML 再导入后 MIDI 仍完全一致。
- **第 2 声线内的局部记号**：三连音（标准整除 divisions 时值）、倚音、单声线内部延音线（`tie start/stop` 同 voice）、力度、渐强渐弱、断音，在 `auto` 和 `preserve` 下往返 MIDI 或记号正常。
- **同值柱式和弦**：`<chord>` 各音 `<duration>` 与主音相同时合并为一个和弦事件，不会误判为复调。
- **干净大谱表的 `auto` 往返**：钢琴 2 个 staff（各自含 2 个 voice）经 `auto` 写出 `&` 简谱再导出 MusicXML，能还原为 1 个 `<part>`、`<staves>2</staves>`、正确的 G2/F4 谱号和 `staff` 标签，MIDI 起止完全一致。
- **既有测试现状**：分批运行 `test_voices.py`、`test_render_voices.py`、`test_polyphonic_layout.py`、`test_musicxml_onsets.py`、`test_convert_measures.py`、`test_convert_rhythm.py`（70 项通过），`test_musicxml_corpus.py`、`test_cross_page_notation.py`、`test_notation_integrity.py`、`test_notation_edges.py`（83 项通过），以及 `test_multi_part_roundtrip.py`、`test_render_batch.py`、`test_multi_measure_rest.py`、`test_jianpu_pages.py` 等（149 项通过，其中 `test_cross_page_notation.py` 与前一批重复执行），全部通过。

## 现有测试覆盖盲区

- `tests/test_musicxml_corpus.py:52-55` 的 `_assert_roundtrip` 硬编码 `polyphony_mode="preserve"`，只测 `preserve` 的 MIDI 与 lane 往返，不测 `auto` 和 `flatten`。
- 内置 4 份样本（`tests/fixtures/musicxml/` 下的 `bach772`、`bach775`、`canon`、`greensleeves`）均为 1～3 小节。逐份统计确认：`<lyric>` 歌词为 0、缺 `<voice>` 的音符为 0、与主音 `<duration>` 不同的 `<chord>` 音为 0。下文 P1-1、P1-2、P1-3 恰好都不在样本覆盖范围内。
- `flatten` 的测试与文档口径不一致：`tests/test_render_batch.py:599` 和 `tests/test_cross_page_notation.py:149` 已改成验证保留独立时值/起拍，而 `tests/test_multi_part_roundtrip.py:264, 348-352` 的测试名称和 docstring 仍称“拍平为单声部输出”，其中 `test_polyphonic_score_flattens_to_single_part` 仅断言 `len(restored) == 1`，对含 `&` 的 `auto` 输出也会通过。

## 问题总览

| 编号 | 级别 | 问题 | 主要位置 |
| --- | --- | --- | --- |
| P1-1 | P1 | 多声部歌词混进同一 `lyric_verse`，重解析丢词/错词/错挂音符；`preserve` 污染首行并重复；正式校验报 error、MusicXML 导出抛错 | `note_marks.py`、`lyric_text.py`、`lyrics.py`、`voice_directions.py` |
| P1-2 | P1 | 时值不同的 `<chord>` 音被写入伪 voice `1:chord:<dur>`，单声部和弦被当成多声线拆散，2 声部变 3 声线 | `domain/parse/xml/events.py`、`domain/score/voices.py` |
| P1-3 | P1 | 重叠声部缺 `<voice>`（或部分缺 `<voice>`）时重叠不判复调，串行拼出超拍单线，MIDI/导出拍位错位且发布校验仅给 warning | `domain/score/voices.py`、`domain/write/jianpu/emission_lanes.py` |
| P2-1 | P2 | 大谱表 `preserve` 文本往返 MusicXML 被 `group_staves` 错配为 3 个 `<part>`，左右手不同声线混入同一 `<staves>2</staves>` | `domain/score/voices.py`、`domain/write/xml/grand_staff.py` |
| P2-2 | P2 | 跨声线 slur 在 `preserve` 丢失、跨谱表 slur 全丢；跨界 tie 使 `auto` 改变 MIDI 起奏、`preserve` 导出孤儿 `<tie type="stop">` | `serializable_links.py`、`midi_writer.py`、`jianpu_text.py` |
| P2-3 | P2 | `flatten` 三套行为分裂：MusicXML 下静默等于 `auto`；渲染只合同步音留下混合形态；无 `musicxml_part_id` 时写出超拍串行文本致拍位后移 | `jianpu_text.py`、`emission_lanes.py`、`render_notation.py` |
| P2-4 | P2 | （跨切发现，非复调独有）弱起/不完全小节被强制当作整拍小节，MIDI 下一小节起音整体后移并记 `小节少拍` | `domain/parse/xml/parts.py` |
| P3-1 | P3 | `preserve_voice_scores` 非幂等：对已拆分的 MusicXML voice 行再次调用会把前面的声线抹成全休止（当前主流程未串联两次） | `domain/score/voices.py` |

---

## P1-1 多声部歌词跨声部混排、丢词错位，`preserve` 污染首行并阻断导出

### 文件位置

- `backend/score_trans/domain/parse/xml/note_marks.py:107-138`：`read_note_lyrics` 把各声部的 `<lyric>` 全部追加到同一个 `measure.text_blocks`，`lyric_verse` 直接取 `<lyric number>`（两个声部通常都是 `1`），块上不记录所属声部 `voice`（`lyric_verse=verse` 在 135 行）。
- `backend/score_trans/domain/write/jianpu/lyric_text.py:36-75`：
  - `_lyric_blocks`（36 行起）同时收集 `measure.text_blocks` 里的歌词块与事件上的 `event.lyrics` / `event.lyric`；
  - `_verse_text`（57 行起）只按 `lyric_verse` 分组并按 `start` 排序，仅在 `start > cursor` 时补间隙时值，每写一个词就执行 `cursor = start + duration`（72 行），不处理不同声部同时刻或重叠的歌词；
  - `lyric_text`（77 行起）把不同 `lyric_verse` 用 ` & ` 连接。
- `backend/score_trans/domain/score/voice_directions.py:7-18`：`_split_directions` 对非 `wedge` / `octave-shift` 的 `text_blocks` 只在 `index == 0`（第 1 声线行）保留（16 行 `elif index == 0`），因此所有声部的歌词块都落到第 1 行分谱；同时各声线行自身的 `event.lyric` 又会触发 `_lyric_blocks` 再生成一遍歌词。
- `backend/score_trans/domain/parse/measures/lyrics.py:236-265`：
  - 无时值前缀的歌词词项在 `lyric_words.py:_lyric_word` 中默认推进 **1 拍**；
  - `_lyric_host`（256 行起）只匹配 `item.voice in (None, "1")` 的事件（264 行），且要求 `item.start <= start < item.start + duration`；超小节的词会被跳过丢弃，同一事件连续被命中时后一个词会覆盖 `event.lyric`。

### 触发输入与实测结果

以下音乐片段均为 `divisions=4`、`4/4`（即 `<duration>4</duration>` 为 1 拍，`<duration>8</duration>` 为 2 拍）。

**例 A：只有第 2 声部有歌词**

- 输入：voice 1 为 `C5 D5 E5 F5` 四个四分音符（无歌词）；voice 2 为 `C4`（二分音符，歌词 `低`，起点 0）和 `G3`（二分音符，歌词 `声`，起点 2）。
- `auto` 生成正文：
  - 旋律行：`1' 2' 3' 4' & h1 h5, |`
  - 歌词行：`/L: h低 h声/`
  - 重解析后 part 0 各事件 `(start, pitches, lyric)` 实测为：
    `('0',[1],'低')`、`('1',[2],None)`、`('2',[3],'声')`、`('3',[4],None)`，第 2 声线的两个事件 `lyric` 均为 `None`。
    也就是 `低` 挂到了高声部第 1 个音 `1'` 上，`声` 挂到了高声部第 3 个音 `3` 上，低声部自己反而没有歌词。
- `preserve` 生成文本包含两行 `// @part ... group=1`：
  - 第 1 行（voice 1 旋律）带 `/L: h低 h声/`，重解析后同样把 `低` 挂在第 1 个四分音符、`声` 挂在第 3 个四分音符上；
  - 第 2 行（voice 2 旋律）带 `/L: 低 声/`，由于 `低`、`声` 均无时值前缀而各占 1 拍，`声` 的 lyric 游标起点为 1，仍落在第 1 个二分音符 `[0, 2)` 内，于是覆盖前一个词的 `event.lyric`：实测第 2 行第 1 个音 `lyric='声'`、第 2 个音 `lyric=None`。

**例 B：两个声部同节奏且各有 4 个不同歌词**

- 输入：voice 1 歌词 `春 风 吹 来`，voice 2 歌词 `低 声 大 地`（各 4 个四分音符）。
- `auto` 生成 `/L: 春 低 风 声 吹 大 来 地/`（8 个词混进同一个 verse 1）。
- 重解析后 voice 1 四个音依次为 **`春 低 风 声`**（原应是 `春 风 吹 来`），`吹 大 来 地` 被丢弃；voice 2 四个音 `lyric` 全部为 `None`。

**例 C：voice 2 歌词使用 `<lyric number="2">`**

- 生成 `/L: 春 风 吹 来 & 低 声 大 地/`。简谱 `/L:` 中的 `&` 表示**多段歌词（verse 2）**而非第 2 声部。
- 实测重解析后 `低 声 大 地` 被挂到 voice 1 音符的 `event.lyrics[2]` 上，voice 2 音符本身 `lyric=None`；`preserve` 模式下第 2 声线行还会再出现一次 `低 声 大 地`。

### 校验与导出链路的实测后果

- `validate_jianpu_document(text, check_measure_durations=True)`（`/syntax/validate` 在 `purpose='publication'` 下正是传 `check_measure_durations=True`，见 `backend/score_trans/exec/syntax/actions.py:59-65`）对例 A 的 `auto` 和 `preserve` 文本均返回 **3 条 `severity='error'`**：
  - 内容均为 `歌词时值超出小节范围，请检查该词的时值。`（位置在第 5 行第 12、14、17 列）。
- 桌面发布前校验（`desktop/src/renderer/src/composables/useRecognitionPublication.ts:137-143`）以 error 数量构造 `phase: 'blocked'`，因此**后端识别自动生成的这类文本会在发布前校验中报错阻断**。
- `jianpu_to_musicxml(text)` 通过 `require_exportable_lyrics` 直接抛出 `JianpuSyntaxError`（`第 5 行第 12 列：歌词时值超出小节范围，请检查该词的时值。`）。
- 工作台预览读取文本页时默认 `recover = not req.strict_syntax`（`backend/score_trans/services/render/batch.py:290`，默认 `strict_syntax=False` 即容错解析），不抛异常，但按上述规则**静默渲染错位和缺词的歌词**。结果是“预览显示错词、正式导出报错/被校验阻断”。

### 影响

声乐/合唱、带多声部歌词的钢琴或器乐 OMR 中极易触发：识别后歌词被搬到错误的音符上或部分丢失，机器生成的正文无法通过自身的发布前歌词校验，也无法直接导出 MusicXML。

### 修复建议

- 歌词块携带所属声部信息（或保留 `(voice, lyric number)` 映射），不要将所有声部的歌词混入同一个 `lyric_verse=1` 块列表。
- `/L:` 的 `&` 在语法里表示多段歌词（verse），不等于多声部；需要明确 MusicXML 多声部歌词与简谱文本的对应规则：
  - 若把声部拆成独立行（`preserve`），每行只根据本行事件的 `event.lyrics` 生成歌词，`_split_directions` 不再把其他声部的歌词块塞进第 1 行；
  - 若用 `&` 声线保留在同一分谱（`auto`），需定义并校验 `/L:` 各 lane 与旋律声线的对应关系（当前 `_lyric_host` 只挂 `voice in (None, '1')`），或在歌词跨声部时给出明确、可编辑的表达，不能合并成一条 verse 1 后任其超时截断。
- 回归测试断言**具体词挂在哪个音高/拍位的事件上**，并验证 `validate_jianpu_document` 无 error、`jianpu_to_musicxml` 不抛错。

---

## P1-2 时值不同的 `<chord>` 音被当作独立声线，拆散和弦并裂出假声线

### 文件位置

- `backend/score_trans/domain/parse/xml/events.py:269`：当 `<chord>` 成员找到主音 `target` 但时长与主音不同时（进入 `_add_event` 的 `target is not None` 分支），执行：
  `event.voice = f"{event.voice or target.voice or '1'}:chord:{duration}"`
- `backend/score_trans/domain/score/voices.py:30-32, 112-133`：`lane_key` 直接把这个合成字符串当作 voice；`events_are_polyphonic`（112 行起）只要发现同 staff、不同 voice 字符串的事件区间重叠就判为复调；`measure_lanes` 也会按这些 key 分组。
- `backend/score_trans/services/render/engraving/lanes.py:19`：渲染层 `_measure_render_lanes` 同样使用 `events_are_polyphonic` / `group_event_lanes`。因此在**尚未生成简谱文本**时，内存模型的排版就已经拆成多条声线。

### 触发输入与实测结果

MusicXML XSD 允许 `<chord>` 音携带与主音不同的 `<duration>`（`<chord>` 音不推进小节位置）。示例（`divisions=4`）：voice 1 的 `C4`（`duration=4`）后紧跟 `<chord/>` 的 `E4`（`duration=2`），再接 `G4`（`duration=4`）。

- 解析出的 3 个事件 `(start, duration, voice)` 为 `(0, 1, '1')`、`(0, 1/2, '1:chord:1/2')`、`(1, 1, '1')`。
- `measure_is_polyphonic` 为 `True`，渲染层 `_measure_render_lanes` 判定需要分 lane。
- `auto` 文本正文：`1 5 h0 & q3 h0.. |` —— 和弦音 E4（`3`）被拆到第二条声线。
- `preserve` 文本：同一个 voice 1 变成两行 `// @part` 分谱，正文分别为 `1 5 0 0 |` 与 `q3 0. 0 0 |`。
- **组合到真实复调中更严重**：在一个原本只有 voice 1、voice 2 两个声部的小节中，只要 voice 1 出现 1 个不同值 `<chord>` 音，`measure_lanes` 就返回 3 个键 `'1'`、`'2'`、`'1:chord:1/2'`，实测 `auto` 正文为：
  `3' 1' 2' 3' & h1 h5, & 0 q3' q0-- |` —— 2 个声部裂成 **3 条 `&` 声线**，多出一条只放该和弦音的假声部；`preserve` 同样会多出一条声线行。

### 影响

- 记谱结构被破坏：柱式和弦被拆成不同声线/谱表，重新导出 MusicXML 后 `<voice>` 结构变成多声线加补休止，而不是一个和弦事件。
- 在孤立样例中简单重解析后的 MIDI `note_on/off` 集合碰巧仍与原模型相等（拆出的音起点与时值被 lane 游标补齐），因此仅测 MIDI 的往返测试抓不到它；但声部数量、谱面条数、和弦形态已经错了。
- 对 OMR 尤其危险：柱式和弦中某一个音被误识别为不同音符时值很常见，这会把一个时值误差放大成“多出一条声部”。

### 修复建议

- 不要用改写 `event.voice` 字符串的方式表达不同值和弦音。保留真实 `voice`，另设显式字段（如和弦组标识与成员偏移/时长标记）或扩展事件模型来承载和弦内不同值成员。
- `lane_key` / `measure_lanes` / `events_are_polyphonic` 只按真实 `(staff, voice)` 分组；若简谱语法确实无法单事件表达和弦内不同时值，应选择明确的有损策略（如合并到主和弦时值并给出警告）或专用记法，而不是伪装成新 voice。
- 增加单声部混合时值 `<chord>`、多声部中混入单个异时值和弦音的测试，断言 `&` 声线数与 `// @part` 行数不增加。

---

## P1-3 重叠声部缺 `<voice>` 时串成超拍单线，MIDI/导出拍位错位且不阻断

### 文件位置

- `backend/score_trans/domain/score/voices.py:30-32`：`lane_key` 中 `voice = (event.voice or "1").strip()`，把缺失 `<voice>` 的事件全部归一成 `"1"`。
- `backend/score_trans/domain/score/voices.py:114-130`：`events_are_polyphonic` 要求不同 `lane_key` 且第 129 行 `if voice_a == voice_b or staff_a != staff_b: continue` —— 同一 lane key 内的重叠事件永远不会判为复调。
- `backend/score_trans/domain/write/jianpu/emission_lanes.py:28-47` 及 `_single_lane_events` / `_measure_event_groups`：非复调时走单线逻辑，按 `start` 排序后交给 `_fill_lane_gaps` 首尾相接，重叠事件被依次追加，导致顺序 token 的总时值之和大于小节容量。

### 触发方式与实测结果

MusicXML 中 `<voice>` 是可选元素。同一 staff 上用 `<backup>` 写入两条时间重叠的音符流（例如 voice 1 为 `C5 D5 E5 F5` 四个四分音符，`<backup><duration>16</duration></backup>` 后接 `C3` 二分、`G3` 二分），构造两种输入：

- 两组音符都不写 `<voice>`；
- voice 1 写 `<voice>1</voice>`，第二组省略 `<voice>`。

实测结果：

- `measure_is_polyphonic` 为 `False`；`auto`、`preserve`、`flatten` 输出的简谱正文**完全相同**（均不含 `&`）：
  - 全缺 `<voice>` 时为 `1' h1, 2' 3' h5, 4' |`；
  - 部分缺 `<voice>` 时为 `1' h1 2' 3' h5, 4' |`。
- 对该文本重新解析（`recover=True` 和严格 `parse_jianpu_score` 均成功返回）：
  - `m.validation_errors` 为 `['小节超拍：实际 8，目标 4']`；
  - 事件的 `start` 变成顺序游标（全缺例为 `0, 1, 3, 4, 5, 7`），而原 XML 模型的 `start` 是重叠时间轴上的 `0, 0, 1, 2, 2, 3`；
  - 实测重解析后的 MIDI 起止边集合与原模型**不相等**：原本第 0、1、2 拍并行的低音被推迟（缺失 `(0.0, 48, True)`、`(1.0, 74, True)` 等原始边，新增 `1.0、3.0、5.0` 拍等错误位置的边）。
- **导出与发布校验均不拦截**：
  - `jianpu_to_musicxml(text)` 正常导出、不抛异常；导出的 MusicXML 重新导入后 MIDI 与原模型依然不相等；
  - `validate_jianpu_document(text, check_measure_durations=True)` 只返回 **`severity='warning'`** 的 `超拍：实际 8 拍，目标 4 拍`，没有 `error` 级诊断。桌面发布前检查按 error 阻断，因此该超拍文本会继续进入渲染和导出。
- 同一 `<voice>` 编号内部若因 `<backup>` 复用而出现同 voice 区间重叠，也可能因 lane 内顺序 token 时值总和超过小节容量，导致带 `&` 的输出在重解析时抛 `第 N 声线超拍` 的 `JianpuSyntaxError`（正式导出直接失败）。

### 影响

MusicXML 导入与转换服务遇到省略 `<voice>`（或部分省略 `<voice>`）的多声部文件时，保存后的简谱正文音高起止拍位整体错位，MIDI 和 MusicXML 导出时间线错误，初始内存模型与重解析文本模型的播放结果不一致，且用户只会看到一条警告或毫无提示。

### 修复建议

- 复调/声线流识别不要只依赖 `<voice>` 标签字符串：利用 `<backup>` / `<forward>` 游标回退构建独立的声部流（track segment）标识；同一 staff 上由游标回退形成的新流若与已有流区间重叠，应作为独立声线参与分组，即使 `<voice>` 缺失或相同。
- `_fill_lane_gaps` / 单线合并保证写出的顺序 token 总时值不超过小节跨度；无法无损单线表达时必须走 `&` 声线或明确报错，禁止生成超拍单线文本后再当 warning 放行。
- 回归测试覆盖全无 `<voice>`、部分缺 `<voice>`、同 `<voice>` 内 `<backup>` 重叠三种输入的 MIDI 与 MusicXML 往返。

---

## P2-1 大谱表 `preserve` 文本往返 MusicXML 被错配为 3 个 `<part>`

### 文件位置

- `backend/score_trans/domain/score/voices.py:229-237`：`_preserve_voice_page` 为每个 voice 生成一行 `replace(score, ..., part_index=len(rows))`，保留了来源 staff 的 `part_staff`（staff 1 的两条 voice 行都是 `part_staff='1'`，staff 2 的都是 `'2'`）。
- `backend/score_trans/domain/write/document_headers.py:10-25`：`_part_name` 为区分同 `musicxml_part_id` 的多个谱表，给行名加上 `(staff N)` 后缀（写出 `name="Piano (staff 1)" group=1` 等，`group=1` 来自 `part_groups.py` 对共享 `musicxml_part_id` 的组号推断）。
- `backend/score_trans/domain/parse/document/part_sections.py:218` 与 `backend/score_trans/domain/score/staff_names.py:24-27`：重解析文本时 `split_staff_name` 把 `"Piano (staff 1)"` 拆回 `part_name='Piano'`、`part_staff='1'`，导致第 1、2 行的 `(part_name, part_staff)` 完全相同，第 3、4 行也相同。
- `backend/score_trans/domain/write/xml/grand_staff.py:14-31`：`group_staves`（14 行起）只在 `first.part_staff == "1"` 且 `score.part_staff == str(len(group) + 1)` 且同名同来源时追加到上一组，否则另起一组。文件 docstring（第 4 行）明确写着：“第二次读到 staff 1 时另起一件乐器”。随后 `combine_staves` / `_column` 把误配到同一组的两个分数当作 staff 1、staff 2 合并并重新编号。

### 触发方式与实测结果

输入 1 个钢琴 `<part>`，含 `staves=2`，staff 1 有 voice 1（`E5 D5 C5` 节奏 1+1+2 拍）与 voice 2（`C4 B3` 两个二分音符），staff 2 有 voice 5（`C3 G2` 两个二分音符）与 voice 6（`F2 A2` 两个二分音符），4 拍完整小节。

执行 `musicxml_to_scores` → `scores_to_jianpu_text(..., polyphony_mode='preserve')` → `jianpu_to_musicxml` 后：

- `preserve` 文本的 4 行顺序为：`staff1 voice1`、`staff1 voice2`、`staff2 voice5`、`staff2 voice6`。
- 导出的 MusicXML 变成 **3 个 `<part>`**（`<part-name>` 全为 `Piano`）：
  - `P1`：`staves` 为空（单谱表），只含 `E5 D5 C5`（原 staff 1 voice 1）；
  - `P2`：`<staves>2</staves>`，其 staff 1 为 `C4 B3`（原 **staff 1 voice 2**），staff 2 为 `C3 G2`（原 **staff 2 voice 5**）—— 两个原属不同手的声部被 `combine_staves` 拼进了一个二声部大谱表；
  - `P3`：`staves` 为空（单谱表），只含 `F2 A2`（原 staff 2 voice 6）。
- 本例中 MIDI 总音高与起止点集合仍等于原模型（已实测 `MIDI after MusicXML roundtrip equals orig: True`），所以只比对总 MIDI 边集合的测试无法发现；但 `<part-list>` 乐器数从 1 变成 3，大谱表组合、谱表与声部归属被破坏。在第三方打谱软件里会呈现为 3 件同名乐器，其中一件大谱表的两个 staff 分别来自原来的左右手。

补充设计取舍说明（不单列为缺陷）：单谱表多声部在 `preserve` 下同样拆成多条同名 `// @part` 行，导出 MusicXML 后是多个同名 `<part>`（如 3 声部赋格导出为 3 个 `Fugue` 声部），而不是回到同一 `<part>` 内的 `<voice>1/2/3`。`auto` 则能还原为 1 个 `<part>` 内的 `<voice>`。

### 修复建议

- 让声线拆分行带有显式的来源声线标识，不要仅靠重复 `part_staff` 传给 `group_staves`；`group_staves` 只合并原始谱表号连续且不重复的行，同一原始谱表的多个 voice 行不得与另一原始谱表的 voice 行拼成一个大谱表。
- 若希望 `preserve` 导出的 MusicXML 仍保留乐器结构，可在导出时按来源 `musicxml_part_id` / 组关系把同一乐器的声线行还原为 `<part>` 内对应 staff 的 `<voice>`，或保持每行一个独立但可区分名称的 `<part>`，不跨手混拼。
- 增加大谱表 `preserve` 文本→MusicXML 的结构断言：`<part>` 数、`<staves>`、各 staff 上的具体音高集合，而不只断言 MIDI 总边集合。

---

## P2-2 跨声线/跨伪声线/跨谱表连线丢失或改变起奏方式

### 文件位置

- `backend/score_trans/domain/write/jianpu/serializable_links.py:18-80`：
  - `_score_with_serializable_slurs`（18 行起）按 `lane_key` 维护 `pending` 配对 slur；`_drop_unpaired_tie_starts`（53 行起）在第 64 行用 `key = lane_key(event)` 配对 tie，且只清理无法配对的 `tie_start`，**没有对称清理孤儿 `tie_stop`**。
- `backend/score_trans/services/export/midi_writer.py:53`：MIDI 延音链键为 `tie_key = (note, event.staff, event.voice or "1")`，因此跨 voice 的 `<tie>` 在源模型 MIDI 中不会连成延音链（前后各产生一次起奏）。
- `backend/score_trans/domain/write/jianpu_text.py:154-170`：`_prepare_scores` 先做 `preserve_voice_scores`（161 行）把声线拆到不同 `score`，再对每个 `score` 执行 `serializable_score`（169 行）。跨声线连线在拆行后分属不同 `score`，局部 `pending` 无法配对。
- 跨谱表连线则在更早的 `_split_part_by_staff`（`backend/score_trans/domain/parse/xml/parts.py`）中被分到不同的 `JianpuScore`，同样无法在任何单个 `score` 的 `serializable_score` 内配成一对。

### 实测结果

1. **伪拆声线跨界 slur**（顺序相接的 voice 1 `C5 D5` 带 slur start，voice 2 `E5 F5` 带 slur stop）：
   - `auto` 合并后文本为 `(1' 2' 3' 4') |`，slur 保留且导出再导入后 `<slur>` 起止标志正确。
   - `preserve` 生成两行 `1' 2' 0 0 |` 和 `0 0 3' 4' |` —— **文本中没有括号，slur 完全丢失**（仅 logger warning：`简谱文本仅支持非嵌套连音线，已忽略 1 个起点和 0 个终点` 及 `0 个起点和 1 个终点`）；导出再导入后 `slur_start` / `slur_stop` 全为 `False`。

2. **跨谱表 slur**（钢琴 staff 1 的 `C5` slur start 至 staff 2 的 `E4` slur stop，两 staff 各自满 4 拍，`validation_errors` 均为空）：
   - `auto` 与 `preserve` 输出文本中均没有 `(` / `)`，导出再导入后所有事件的 `slur` 标志均为 `False`，同样只产生被忽略的 slur warning。

3. **伪拆声线跨界 tie**（voice 1 的 `C4` 带 `<tie type="start"/>`，紧接 voice 2 的同音高 `C4` 带 `<tie type="stop"/>`）：
   - 源模型 MIDI 实测 C4 有 **2 次起奏**（第 1 拍和第 2 拍各一个 `note_on`），原因是 `midi_writer.py` 的 `tie_key` 含 `voice`。
   - `auto` 合并后文本为 `3' 1~ ~1 2 |`（前音后缀 `~`、后音前缀 `~`），重解析后两音被连成一条延音链：**第 2 拍的再次起奏消失**，C4 从第 1 拍持续到第 3 拍。实测重解析后及导出 MusicXML 后的 MIDI 均与源模型不相等。
   - `preserve` 文本第 1 行为 `3' 1 0 0 |`、第 2 行为 `0 0 ~1 2 |`；导出 MusicXML 后实测 part 0 的 C4 没有任何 `<tie>`，part 1 的 C4 却带有 **`<tie type="stop"/>` 与 `<tied type="stop"/>`** —— 生成一个没有对应 `start` 的孤儿 `<tie type="stop">`。

### 影响

钢琴跨左右手连线、OMR 把单旋律句读误拆到多个 voice 时的 slur/tie 都会受影响：连线在输出谱面中丢失（仅后台日志警告），或延音线在 `auto` 文本往返后把重新起奏变成延音持续，改变实际听感。

### 修复建议

- 在声线或谱表拆分之前建立连线配对关系（记录 slur/tie 起止事件或目标 `source_id`），待拆行/合并完成后按目标事件位置重建 `(`、`)` 与 `~`，而不是拆行后靠各行局部 `pending` 猜配。
- 对最终无法表达的连线残端做双向清理（孤儿 `tie_stop` 同样清除），并输出带来源小节定位的用户可见 warning。
- 统一跨 voice tie 在源模型 MIDI 与文本合并后 MIDI 中的语义，避免同一乐谱在写文本前后一个重奏、一个连奏。

---

## P2-3 `flatten`（界面“合并”）三套行为分裂，与文案和手册不一致

### 位置与现状依据

- 文案与手册：
  - `desktop/src/renderer/src/i18n/locales/zh-CN/settings.ts:159-161`：设置项 `polyphony: '声线处理'`，选项为 `'自动'`、`'保留'`、`polyphonyFlatten: '合并'`（英文对应 `'Flatten'`）。
  - `docs/jianpu-syntax.md:173`："`flatten` 将它们合并为单线。重叠旋律合并后可能失去原先的同时性。"
- 写出层（MusicXML 来源）：`backend/score_trans/domain/write/jianpu_text.py:61-62` 与 `164-165`：当 `musicxml_part_id` 非空时，把 `polyphony_mode` 从 `flatten` 改成 `auto`。
- 写出层（非 `musicxml_part_id` 来源）：`backend/score_trans/domain/write/jianpu/emission_lanes.py:96-97`：返回 `[measure.events]`（按文档顺序把多个 lane 的事件首尾相接）。
- 渲染层：`backend/score_trans/services/render/batch.py:88` 把 `req.polyphony_mode` 传给 `display_voices`；`backend/score_trans/domain/notation/render_notation.py:74, 92-120` 的 `_voice_rows` → `_merge_measure` → `_merge_onsets` 只把同起点、同时值、无独立记号的音合成一个多音和弦事件，遇到重叠异节奏返回 `None`，原样保留多声线。
- 提交与测试背景：提交 `79b7b5035`（`fix: 拍平 MusicXML 时保留重叠声线的起拍位置`）有意将 MusicXML 的 `flatten` 改成保留起拍，`tests/test_cross_page_notation.py:149` 与 `tests/test_render_batch.py:599` 已按新语义断言；但 `tests/test_multi_part_roundtrip.py:264, 342-352` 的名称、注释和 docstring 仍保留“拍平为单声部输出（旧行为）”的旧描述。

### 实测结果

1. **MusicXML 来源分数**（`musicxml_part_id` 非空）调用 `scores_to_jianpu_text(..., polyphony_mode='flatten')`：输出与 `auto` 完全一致（含 `&` 的 `1' 2' 3' 4' & h1, h5, |`），并未合并成单线。
2. **工作台渲染 `display_voices(..., 'flatten')`**：对两小节文本 `1 2 3 4 & 1 2 3 4 | 1 2 3 4 & h1, h5, |`：
   - 第 1 小节（同节奏）被合成 4 个柱式和弦事件，`pitches` 分别为 `[1,1]`、`[2,2]`、`[3,3]`、`[4,4]`（两个同度声部被写成带重复音的柱式和弦，导出 MusicXML 为主音加 `<chord/>` 同音音，渲染不再分 lane）；
   - 第 2 小节（异节奏）`_measure_render_lanes` 仍返回非空，**依旧按两条声线渲染**。
   - 结果是同一份谱按小节随机表现为“柱式和弦括号”或“多声线”，既不统一也不是单旋律线。
3. **无 `musicxml_part_id` 的分数**（例如 `parse_jianpu_score('1=C\n4/4\n1 2 3 4 & h1, h5, |\n')` 得到的 `score`）调用公共函数 `score_to_jianpu_text(sc, polyphony_mode='flatten')`：
   - 输出 `'1=C\n4/4\n1 2 3 4 h1, h5, |'`（4/4 小节写了 8 拍）；
   - 重解析后 `validation_errors=['小节超拍：实际 8，目标 4']`；
   - 经 `jianpu_to_musicxml` 导出再导入后，原第 2 声线的 `C3`（MIDI 48）与 `G3`（MIDI 55）起音从原来的 **`0.0` 和 `2.0` 拍** 变成 **`4.0` 和 `6.0` 拍**（实测 note_on 序列从 `[(0,48),(0,60),(1,62),(2,55),(2,64),(3,65)]` 变为 `[(0,60),(1,62),(2,64),(3,65),(4,48),(6,55)]`），并行旋律被错排成了先后串行。

### 修复建议

- 明确并统一产品语义：界面“合并”/手册“合并为单线”与代码“保留独立时值只合同步音”二者只能取其一（或拆成两个命名清晰的模式）。
- 消除 `emission_lanes` 与 `render_notation` 两套不一致的 `flatten` 实现，不要在 `musicxml_part_id` 上隐式把 `flatten` 切到 `auto` 却在另一入口保留旧拼接逻辑。
- 同步更新手册 `docs/jianpu-syntax.md:173`、界面文案与测试 docstring，修正仅断言 `len(restored) == 1` 的弱测试。

---

## P2-4（跨切发现）弱起/不完全小节被强制拉成整拍，播放多出空白拍

> 该问题不局限于复调，单声部弱起也完全相同；因在钢琴/合唱复调识别中高频出现，记录在此供一并修复。

### 位置

`backend/score_trans/domain/parse/xml/parts.py:127-155`：`_normalize_measure` 第 134 行固定 `target = Fraction(beats * 4, beat_type)`，第 153 行把 `measure.duration` 设为 `target`，未处理 `measure implicit="yes"` 的弱起/不完全小节，导致 `actual < target` 时写入 `小节少拍` 到 `validation_errors`（148 行）。播放时间轴（`playback_timeline.py` 的 `measure_boundaries`）按 `measure.duration` 推进后续小节起点。

### 实测结果

- 4/4、`implicit="yes"` 的弱起小节只有 1 个四分音符（如 G4，跨度 1 拍），后接满拍第 1 小节：
  - 弱起小节 `span_duration=1`、`duration=4`、`validation_errors=['小节少拍：实际 1，目标 4']`；
  - **源内存模型的 MIDI** `note_on` 拍点实测为：复调版 `[(0.0, 60), (0.0, 67), (4.0, 65), (4.0, 69)]`，单声部版 `[(0.0, 67), (4.0, 69)]` —— 正拍本应在第 1 拍到来，却推迟到了第 **4** 拍，中间多出 3 拍空白。
- `auto` 文本把弱起声线补成 `5 h0. & 1 h0. |`，`preserve` 写成 `5 0 0 0 |`（补满 4 拍）。因为重解析后的 MIDI 与“已经错误的源模型 MIDI”一致，普通 MIDI 往返测试也不会报错。

### 修复建议

- 识别 `implicit="yes"`（及首尾不完全小节）并按实际跨度设置小节播放时长，不记 `小节少拍`；弱起小节写出简谱和导出 MIDI 时保持真实拍长。

---

## P3-1 `preserve_voice_scores` 非幂等（当前主流程未直接触发）

### 位置与机制

- `backend/score_trans/domain/score/voices.py:187-214`：`_complete_musicxml_staves` 在第 196 行执行 `available = {_staff_key(score)[1]: score for score in staves}`，其中 `_staff_key` 使用 `(musicxml_part_id or (part_index, part_name), part_staff or '1')`。
- 对已执行过一次 `preserve_voice_scores` 的 MusicXML 行，同一原谱表的所有 voice 行共享同一个 `_staff_key`，在第 196 行的 dict 中**互相覆盖，只留下最后一条 voice 行的 `score` 对象**。随后 `_voice_measures` 又只从这一个 `score` 的事件里按各 voice 过滤事件（其他 voice 的事件已不在该对象中），于是其余 voice 全部被填成休止符。

### 实测与触发边界

- 对两声部 MusicXML 分数：调用一次 `preserve_voice_scores` 得到 2 行有效音符；再调用一次 `preserve_voice_scores` 后，第 1 行变成 4 个 `('1', 'rest')` 事件（voice 1 音符全部消失），只剩第 2 行保留音符；`display_voices(已拆行结果, 'preserve')` 同样让第 1 行变成单个全小节休止 `('1', 'rest', 4)`。
- **当前主流程审计结论**：检查了 `services/jianpu/recognized_page.py`、`services/correct/correction_service.py`、`services/render/batch.py`、`services/render/main.py` 的调用顺序，它们都是对原始 `musicxml_to_scores` 结果或重新解析的文本结果调用一次 `preserve_voice_scores` / `display_voices`，**没有发现直接把已 `preserve` 拆行的结果再次传入的现行链路**。因此本项定为 P3 接口隐患而非现行线上故障。

### 修复建议

- 给拆出的行记录显式来源声线标识，避免用 `(musicxml_part_id, part_staff)` 区分已经按声线拆开的行；或在 `preserve_voice_scores` 入口检测输入已是展开后的 voice 行并保持幂等，补充幂等性回归测试。

---

## 建议修复顺序与回归验收标准

1. **优先修三个 P1（都会直接破坏识别正文或阻断发布导出）**：
   - P1-1 多声部歌词：验收以 `validate_jianpu_document(..., check_measure_durations=True)` 无 error、`jianpu_to_musicxml` 不抛错，且逐音节核对所挂载事件的音高与起点拍位为准。
   - P1-2 `:chord:` 伪 voice：验收以 `&` 声线数和 `// @part` 行数不因和弦内音时值差异而增加为准，而不只看 MIDI 边集合。
   - P1-3 缺 `<voice>` 重叠流：验收以重解析后 MIDI 起止与源模型完全一致、无单线超拍为准。
2. **再修 P2**：
   - P2-1 `preserve` 与 `group_staves` 冲突：断言 MusicXML 的 `<part>` 数量、`<staves>` 及各 staff 音高归属正确；
   - P2-2 跨声线/跨谱表连线：断言 slur 起止与 tie 链在拆行/合并后仍存在且不起孤儿 `<tie>`，同时统一 MIDI 起奏行为；
   - P2-3 `flatten` 契约：先定产品语义再统一写出、渲染、文案、手册与测试；
   - P2-4 弱起小节拍长（跨切修复）。
3. **补齐测试盲区**：
   - 给 `tests/test_musicxml_corpus.py` 增加 `auto` 模式（及明确语义后的 `flatten`）往返参数；
   - 补充多声部歌词、混合时值 `<chord>`、缺 `<voice>` 重叠流、跨声线/跨谱表连线、大谱表 `preserve` 结构往返的固定样本测试；
   - 结构类问题必须断言声线数、分谱数、staff/voice 归属和歌词挂载位置，避免只测总 MIDI 音符集合而漏检结构错乱。
