# 和弦与中途转调审查记录

[文档目录](README.md) · [审查与自动检查](code-review.md) · [简谱文本语法](jianpu-syntax.md)

审查分支 `codex/chord-harmony`，基线提交 `2430402f`（2026-12-22）。覆盖 `/C:` 和弦标记与 MusicXML `<harmony>` 的解析、导入导出、移调和渲染，以及文本与 MusicXML 的中途转调（中途换调号）。

本文只记录当前基线仍可复现的问题。当前工作区无未提交改动，`tests/test_jianpu_chords.py` 为 56 passed，桌面端 `scripts/test-jianpu-chords.mjs` 为 6 passed；先前临时工作区中的测试失败已不再复现，不再列入。

严重程度：

- **P0**：数据不可恢复损坏或核心流程完全不可用。
- **P1**：常见工作流失效或静默生成错误乐谱。
- **P2**：特定但合法的输入产生错误结果、错误展示或功能缺失。
- **P3**：健壮性、边界条件或版面可用性问题。

## 问题总览

| 编号 | 级别 | 问题 | 主要位置 |
| --- | --- | --- | --- |
| M1 | P1 | 多分谱/多页带 `/L:`、`/C:` 块或前一分谱无收尾 `|` 时，`rekey_text` 返回 `parse_error` | `backend/score_trans/domain/transpose/rekey.py` |
| M2 | P1 | MusicXML 跨分谱合并调号/拍号/divisions，导出再回读篡改其他分谱音级 | `backend/score_trans/domain/parse/xml/structure.py`、`part_attributes.py`、`musicxml.py`、`domain/omr/measures.py` |
| C1 | P1 | MusicXML 标准 `<kind>` 映射不完整，`mMaj7` 写出非法的 `minor-major-seventh` | `backend/score_trans/domain/notation/harmony.py`、`domain/write/xml/harmony.py` |
| M3 | P2 | MusicXML 只读每小节第一个 `<attributes>` 且不感知小节内位置 | `structure.py`、`part_attributes.py`、`xml/events.py` |
| M4 | P2 | 渲染页眉与首小节实际调拍不一致；多分谱后续分谱初始调拍不显示 | `services/render/engraving/page_headers.py`、`attributes.py`、`cells.py` |
| M5 | P2 | 桌面 `hasUnfinishedKey` 不掩蔽多行 `/L:`、`/C:` 块，删除中途调号被误判为 `no-key` | `desktop/src/renderer/src/utils/jianpuTranspose.ts` |
| C2 | P2 | MusicXML `<degree>` 降级为 `kind="other"`，导出丢失 `<degree>` | `backend/score_trans/domain/parse/xml/harmony.py`、`domain/write/xml/harmony.py` |
| C3 | P2 | `_merge_degrees` 按子串去重，吞掉 `add1` 等 degree | `backend/score_trans/domain/parse/xml/harmony.py` |
| C4 | P2 | `degree-type=alter` 生成的 `Cb5` 在文本往返后根音漂移 | `backend/score_trans/domain/parse/xml/harmony.py`、`domain/notation/harmony.py` |
| C5 | P2 | 注释、标题、歌词中的 `/C:` 文本被误报为非法和弦块 | `backend/score_trans/domain/parse/measures/chords.py` |
| C6 | P2 | 桌面 `transposeOctave` 重拼写和弦降号、漏转多行 `/C:`、跳过带前导空格的标签 | `desktop/src/renderer/src/utils/jianpuTranspose.ts` |
| M6 | P3 | 续页只有标题，没有当前调号/拍号提示 | `services/render/engraving/page_headers.py` |
| M7 | P3 | `<fifths>` 解析健壮性：非法文本抛未捕获异常，越界/缺失静默回退 C | `structure.py`、`part_attributes.py` |
| C7 | P3 | 和弦小节边界与 `<offset>` 处理：越界 offset 写出不可解析的 `/C:` 文本 | `domain/parse/xml/harmony.py`、`domain/write/jianpu/chord_text.py`、`domain/parse/measures/chords.py` |

## 中途转调问题

### M1（P1）多分谱/多页文档 `rekey_text` 整体 `parse_error`

**位置**

- `backend/score_trans/domain/transpose/rekey.py:54-59`：`rekey_text` 用单分谱 `parse_jianpu_score(text)` 做整篇校验。
- `backend/score_trans/domain/parse/jianpu_text.py:6`：导入的 `parse_jianpu_score` 来自 `score_reader.py`，会把多个 `// @part` / `// @page` 扁平化为单个连续乐谱。
- `rekey.py:65-70`、`rekey.py:232-246`：`_split_lyric_block` 从第一个 `/L:` 或 `/C:` 行切到文末，修复解析入口后可能截断后续分谱正文。

**触发方式与实际结果**

非最后分谱末尾带歌词块（和弦块 `/C:` 同理）：

```text
// @part 1 name="A"
1=C
4/4
1 2 3 4 |
/L: 春 风 吹 来 /
// @part 2 name="B"
1=G
4/4
5 6 7 1 |
```

- `parse_jianpu_parts` 正常解析为 2 个分谱。
- 修改 part2 调号为 `1=G` 后调用 `rekey_text`：返回 `skip_reason="parse_error"`，`detail` 为 `第 7 行第 1 列：歌词块必须放在简谱正文之后，结束符 / 后不能有内容`，`text` 原样未变。
- 换成 `/C:` 块：`第 6 行第 1 列：和弦块结束符 / 后不能跟随其他正文内容`（多行块报 `和弦块缺少结束符 /`）。
- 多页场景：`// @page 1` 末尾有 `/L:`、后接 `// @page 2 ... 1=C` 同样返回 `parse_error`。

前一分谱末尾小节缺少收尾 `|`，后一分谱含调号：

```text
// @part 1 name="A"
1=C
4/4
1 2 3 4
// @part 2 name="B"
1=G
4/4
5 6 7 1 |
```

- `parse_jianpu_parts` 正常解析为 2 个分谱。
- 无论改 part1 还是 part2 调号，`rekey_text` 均返回 `parse_error`：`第 6 行第 1 列：调号 1=G 必须写在该小节音符之前，不能写在音符后面。请把调号移到小节开头或紧跟在小节线 | 之后。`

**影响**

- 桌面端 `classifyKeyEdit` 对上述场景仍返回 `transposable`（实测多分谱 `/L:` 块、多页 `/C:` 块均如此），会继续发起自动转调请求。
- `useAutoTranspose.ts:119-127` 收到 `parse_error` 后抛 `InvalidTransposeSourceError`，回滚基线并提示警告；正文停留在“新调号 + 旧音级”状态，试听和后续导出变成错谱。

**修复建议**

- `rekey_text` 的校验改用文档级解析入口 `parse_jianpu_parts`（与编辑区、预览一致），或复用渲染/解析流程的结果，避免单分谱解析器与多分谱文档不一致。
- 同步修改 `_split_lyric_block`：按块起止范围保护多个 `/L:`、`/C:` 块，而不是从第一个块切到文末，否则后续分谱正文会被当作保护块而不转调。
- 补充测试：多分谱/多页非末尾块 + 后页调号变化；前一分谱无尾部 `|` + 后一分谱调号变化；块后仍有正文时不被截断。

### M2（P1）MusicXML 跨分谱泄漏调号/拍号/divisions

**位置**

- `backend/score_trans/domain/parse/xml/structure.py:41-61`：`_page_declarations` 遍历所有 `<part>`，按小节序号用 `setdefault` 合并 `tempos/meters/keys/divisions`。
- `backend/score_trans/domain/parse/xml/part_attributes.py:86-118`：每个分谱的 `_update_attributes` 都读取共享 `declarations.keys/meters/divisions`。
- `backend/score_trans/domain/parse/musicxml.py:73-108`：`page_start`/`reference_end` 是跨分谱共享状态，末尾把最长分谱的状态写入单一 `document_state` 供下一页继承。
- `backend/score_trans/domain/omr/measures.py:22-49, 80-96`：`measure_grid` 同样使用 `_page_declarations` 并把共享 grid 拍号用于缺失小节占位。

**触发方式与实际结果**

1. 调号泄漏：part1 第 2 小节从 C 转 G（`<fifths>0→1`），part2 第 2、3 小节没有本地 `<attributes>` 调号变化，part2 本来一直 C。
   - `target_key="auto"`：part2 第 2、3 小节被错设为 G，`source_key`/`target_key` 都为 G，原本 C 调 `1 2 3 4` 被按 G 调重读为 `4 5 6 b7`，输出文本凭空出现 `1=G`。
   - 显式 `target_key="C"`：part2 的 `source_key` 仍被泄漏为 G，并误报警告 `小节 2 检测到中途调号变化：C -> G；目标简谱调保持 C`。
   - 多页：part1 的 `1=G` 写入 `document_state` 后，下一页 part2 也被按 G 读取（实测 page2 中 part2 的 D 变成 degree 5，应为 degree 2）。

2. 拍号泄漏：part1 第 2 小节改 3/4，part2 第 2 小节无拍号变化。
   - part2 第 2 小节被设为 `beats=3`，原本合法的 4 拍小节产生校验错误 `小节超拍：实际 4，目标 3`。

3. 应用自身导出 → 回读损坏：
   - 原始 part1 在第 1→2 小节转 C→G，part2 保持 C，part2 音级为 `[[1,2,3,4],[5,6,7,1]]`。
   - `scores_to_musicxml` 导出后 `musicxml_to_scores(..., target_key='auto')` 回读：part2 keys 变为 `['C','G']`，degrees 变为 `[[1,2,3,4],[1,2,3,4]]`；输出文本出现 part1 的 `1=G` 泄漏到 part2。单分谱 roundtrip 正常。

4. OMR 占位小节污染：part1 第 2 小节为 3/4，part2 只有第 1 小节（4/4）和第 3 小节（4/4）、缺第 2 小节。
   - `measure_grid` 生成的共享 grid 第 2 小节拍号为 `(3,4)`，`_fill_gaps` 给 part2 插入的第 2 小节占位休止被写成 `3/4`、`duration=6`。

**影响**

- 多分谱 MusicXML 导入以及本应用多分谱导出再导入会静默改变音级和调号。
- 拍号泄漏造成整小节校验错误；OMR 会生成错误拍号的休止小节。

**修复建议**

- 停止按小节序号跨分谱合并 `keys/meters/divisions`：每个 `<part>` 独立维护属性流并从小节内本地 `<attributes>` 继承。
- `_update_attributes` 只消费当前分谱的本地声明；若 tempo 等确需共享，单独定义，不影响调拍。
- 多页多分谱时按 part id 保存 `DocumentState` 的 key/meter/divisions，翻页时各分谱继承自己的上一页状态，不用单一 `reference_end` 代表所有分谱。
- OMR 的 `measure_grid` 与占位小节拍号按缺失分谱自身继承的拍号/divisions 决定，或明确共享拍号变更语义后再应用。
- 增加多分谱导出→回读、跨页多分谱、分谱拍号不同、OMR 缺小节占位的回归测试。

### M3（P2）MusicXML 只读取每小节第一个 `<attributes>` 且不感知小节内位置

**位置**

- `structure.py:49`：`measure.find(_q(ns, "attributes"))`。
- `part_attributes.py:98`：`xml_measure.find(_q(ns, "attributes"))`。
- `part_attributes.py:100-107`：只有第一个 `<attributes>` 含 `<key>` 时才会覆盖 `next_key`。
- `xml/events.py` 读取小节事件时不再处理 `<attributes>`，事件按整小节单一 `measure.target_key` 读取。

**触发方式与实际结果**

1. 拆分 `<attributes>`：第 2 小节第一个 `<attributes>` 只有 `<divisions>`，第二个含 `<key><fifths>1</fifths>`，第 3 小节无 key 变化。
   - 实测所有小节 key 仍为 C，第 2、3 小节的 D 被读成 degree 2（应为 G 调 degree 5）；调号变化永久丢失并影响后续小节。

2. 小节中部调号变化（前有旧 key attributes，后有新 key attributes）：
   - 新 key 被忽略，第 2、3 小节保持 C（keys `['C','C']`，degrees `[[1,2],[2]]`）。

3. 仅有一个位于小节中部的 `<attributes>`（第 2 小节先 note C，再 attributes key G，再 note D；第 1 小节建立 C）：
   - 第 2 小节整小节被设为 G，degrees 变为 `[4,5]`；前半小节 C 被追溯按 G 调误读为 4（应为 1），第 3 小节为 G 调 degree 5。

**影响**

- 合法的拆分 `<attributes>` 会丢失中途调号，导致后续音符全部按旧调读谱。
- 小节中部换调要么丢失，要么把变更前的音符也按新调重读。

**修复建议**

- 扫描小节内所有 `<attributes>` 而不只是第一个；对不含音符边界的属性合并（如 divisions 与 key 分开声明）按出现顺序生效。
- 对位于音符之后的调号/拍号变化，按 MusicXML 语义从该位置起生效：按属性边界切分小节/事件段，或至少写回时生成小节内调号；若产品语法不支持小节内换调，应报可定位警告而不是追溯套用整小节。
- 补充拆分 attributes、小节中部调号（单个/多个 attributes）测试。

### M4（P2）渲染页眉与首小节实际调拍不一致，多分谱初始调拍不显示

**位置**

- `backend/score_trans/services/render/engraving/page_headers.py:136-138`：页眉使用 `score.target_key`、`score.beats`、`score.beat_type`。
- `backend/score_trans/domain/write/jianpu/notation_body.py:19-23`：文本写出 `_header` 使用首小节 `first.target_key`、`first.beats_per_measure`、`first.beat_type`。
- `backend/score_trans/services/render/engraving/attributes.py:34-67`：`_changed_measure_attributes` 只在存在前一个 cell 时比较。
- `backend/score_trans/services/render/engraving/cells.py:80-81`：`previous is not None` 才计算属性标签，首个 cell 不生成 `measure-attribute`。

**触发方式与实际结果**

1. 首行行内调号：`4/4\n1=G 5 6 7 1 |`（或带 `title=T`）。
   - 解析结果 `score.target_key='C'`、首小节 `target_key='G'`；文本写出 `1=G`，但渲染页眉是 `1=C    4/4    ♩=120`，且无 `measure-attribute` 标签。

2. 重复首调号：`1=G\n1=C\n4/4\n1 2 3 4 |`
   - `score.target_key='G'`、首小节 `'C'`；写出 `1=C`，渲染页眉 `1=G`，无标签。
   - `rekey_text` 对“在已有 `1=C` 上方插入 `1=G`”返回原文不变，这种状态可由正常编辑路径产生。

3. 首小节行内拍号：`title=T\n1=C 3/4\n1 2 3 |`
   - 首小节拍号 `3/4`，`score.beats=4`；写出 `3/4`，渲染页眉仍为 `4/4`。

4. 多分谱不同初始调拍：part1 `1=C 4/4`，part2 `1=G 3/4`
   - 渲染页眉只显示 `1=C    4/4    ♩=120`，没有 `measure-attribute` 标签；part2 的 `1=G` 和 `3/4` 完全不可见。
   - part2 若在后续小节中途转调，中途调号标签能显示，但初始调号始终缺失。

**影响**

- 预览/PDF 调号或拍号页眉与实际音符、导出文本不一致；多声部谱第二声部初始调拍不可见。

**修复建议**

- 统一页眉数据源：取首小节的 `target_key`、`beats_per_measure`、`beat_type`；或在解析时同步把首小节行内声明回填到 `score` 级字段，避免两套状态漂移。
- 首个 cell 也参与属性显示：以页眉/score 默认值为基准，某分谱首小节调拍与基准不同时在首小节生成 `measure-attribute` 标签；后续比较继续按分谱进行。
- 增加行内首调号/首拍号、重复首调号、多分谱不同初始调拍的渲染测试。

### M5（P2）桌面 `hasUnfinishedKey` 不掩蔽多行 `/L:`、`/C:` 块

**位置**

- `desktop/src/renderer/src/utils/jianpuTranspose.ts:24-38`：`detectKeyChanges` 先使用 `maskJianpuChordBlocks(maskJianpuLyricBlocks(text))`。
- `desktop/src/renderer/src/utils/jianpuTranspose.ts:108-120`：`hasUnfinishedKey` 只逐行跳过以 `/L:`、`/C:`、`L:`、`@text ` 开头的行，不跳过块延续行。
- `desktop/src/renderer/src/utils/autoTransposeGate.ts:56-72`：只有 `transposable` / `key-removed` 才借出待转调请求。

**触发方式与实际结果**

旧文本含中途 `1=G` 以及多行歌词块（块延续行含 `1=`）：

```text
1=C
4/4
1 2 3 4 |
1=G
5 6 7 1 |
/L: 春 风 |
1= x |
/
```

删除中途 `1=G` 后：

- `detectKeyChanges` 正确忽略块内容，返回 `['0:C']`。
- `hasUnfinishedKey` 把延续行 `1= x |` 计为未完成调号，`classifyKeyEdit` 返回 `no-key`（应为 `key-removed`）。
- 单行 `/L: 1= x /` 时返回 `key-removed`；多行 `/C:` 块同样返回 `no-key`。
- `AutoTransposeGate.takePending` 收到 `no-key` 返回 `null`，不发自动转调请求；编辑区保留旧音级。
- 后端 `rekey_text` 对该删除场景本身返回了正确的转调文本，故障仅在桌面门控。

**影响**

- 含多行歌词/和弦块且内容出现 `1=` 的乐谱，删除中途调号后自动转调静默不执行，留下“旧音级 + 已回退调号”的错谱。

**修复建议**

- `hasUnfinishedKey` 扫描前复用 `maskJianpuChordBlocks(maskJianpuLyricBlocks(text))`，再逐行检查，避免两处维护两套块识别逻辑。
- 增加桌面单测：多行 `/L:`、`/C:` 延续行含 `1=` 时删除中途调号应返回 `key-removed`；块内未完成 `1=` 不应导致已有调号编辑变成 `no-key`。

### M6（P3）续页没有调号/拍号页眉

**位置**

- `backend/score_trans/services/render/engraving/page_headers.py:217-300, 327`：第一页使用 `headers.first`（标题 + `score-meta`），后续页只使用 `headers.continuation`（仅 `continuation-title`）。
- `engraving/attributes.py` 只在属性相对前一 cell 变化时输出小节标签。

**实际结果**

- 续页只有标题，没有 `score-meta`（调号/拍号/速度）。
- 若转调发生在第 1 页中间，第 2 页没有任何持续调号显示；若第 2 页首小节恰好转调，该小节会显示 `1=G` 标签，但页眉仍无调号/拍号。
- 多分谱首 cell 不显示初始属性（见 M4）；跨页后读者只能依赖上一页记忆或逐小节标签。

**影响**

- 跨页排练或演奏时缺少当前调号、拍号提示，易误读。

**修复建议**

- 续页页眉增加紧凑的当前调号/拍号，或在每页首小节/系统首输出当前调拍标签，并保证中途转调后后续页可见当前调号。

### M7（P3）`<fifths>` 等属性解析健壮性

**位置**

- `backend/score_trans/domain/parse/xml/structure.py:57`：`FIFTHS_TO_KEY.get(int(fifths), "C")`。
- `backend/score_trans/domain/parse/xml/part_attributes.py:105-107`：同样直接 `int(fifths)`。
- 相邻风险（按代码路径检查，未逐一实测）：`structure.py:38-40` 的 `int(beats)` / `int(beat_type)`、`structure.py:60` 的 `int(divisions)`、`part_attributes.py:121-124` 的 `int(local)`。

**实测结果**

- `<fifths>abc</fifths>`：抛出未捕获 `ValueError: invalid literal for int() with base 10: 'abc'`，整个 MusicXML 导入中断。
- `<fifths>9</fifths>`（超出常规 -7..7）：静默回退为 `C`，无警告。
- `<key/>`（缺少 `<fifths>`）：静默保持/回退 `C`，无警告。

**影响**

- 畸形 MusicXML 抛未处理异常而不是可定位的格式错误；越界或缺失值静默当成 C 调，可能造成整曲错误转谱且无提示。

**修复建议**

- 用安全解析函数读取 `fifths`，校验整数及支持范围，失败时发出本地化 warning（带小节/分谱定位）并保持该分谱前一个有效调号；不要用裸 `int()` 或静默默认 C。
- 同样包裹 `beats`、`beat-type`、`divisions` 的解析。

## 和弦实现问题

### C1（P1）MusicXML 标准 `<kind>` 映射不完整，`mMaj7` 写出非法值

**位置**

- `backend/score_trans/domain/notation/harmony.py:11-39`：`KIND_SUFFIX` / `REVERSE_KIND_SUFFIX`。
- `backend/score_trans/domain/write/xml/harmony.py:45-48`：`kind.text = spec.kind`。

**触发方式与实际结果**

- 输入 `/C: {CmMaj7} /`（或文本解析）得到 `kind="minor-major-seventh"`、`kind_text="mMaj7"`。`jianpu_to_musicxml` 写出 `<kind>minor-major-seventh</kind>`；MusicXML 标准中该和弦的 kind 值应为 `major-minor`，`minor-major-seventh` 不在标准枚举内。
- 标准 MusicXML `<kind>major-minor</kind>` 未包含在 `KIND_SUFFIX` 中：导入显示为 `Cmajor-minor`，导出变成 `<kind text="major-minor">other</kind>`。
- 其他标准 kind 如 `augmented-seventh`、`power`、`Neapolitan`、`Tristan` 同样未映射：导入显示为 `Caugmented-seventh`、`Cpower`、`CNeapolitan`、`CTristan`，导出退化为 `kind="other"` 加原始文本。

**影响**

- 生成不合法的 MusicXML `<kind>` 值，第三方软件可能拒绝或误读。
- 常用标准和弦 kind 在导入导出后失去标准语义，标签显示也不符合常规和弦名。

**修复建议**

- 按 MusicXML kind 枚举补全映射，将 `minor-major-seventh` 改为标准 kind `major-minor`，同时保留显示后缀 `mMaj7` 的双向映射。
- 为缺失的标准 kind 提供规范显示名和往返映射，未知 kind 仍走显式 `kind_text` 回退并保留可诊断信息。
- 增加所有标准 kind 的导入→文本→导出→回读测试。

### C2（P2）MusicXML `<degree>` 降级为 `kind="other"` 且导出丢失 `<degree>`

**位置**

- `backend/score_trans/domain/parse/xml/harmony.py:151-156`：合并 degree 后缀后，只要与 `kind_suffix(spec)` 不同就把 `spec.kind` 改为 `other`、`kind_text` 设为整段后缀。
- `backend/score_trans/domain/write/xml/harmony.py:38-57`：只写 `<kind>`、`<bass>`、`<staff>`，不写 `<degree>`。

**触发方式与实际结果**

- `C major` 加 `<degree><degree-value>9</degree-value><degree-type>add</degree-type></degree>`：导入文本为 `/C: w{Cadd9} /`；导出 MusicXML 为 `<kind text="add9">other</kind>`，没有 `<degree>` 元素。
- `C major-seventh` 加 add9：文本 `/C: w{Cmaj7add9} /`，导出 `<kind text="maj7add9">other</kind>`，基础 kind `major-seventh` 丢失。
- 两个 degree 的情况文本为 `C(add1,add11)`，导出同样为 `<kind text="(add1,add11)">other</kind>`。

**影响**

- 再导出后 MusicXML 标准语义丢失：第三方软件无法从 `kind=other` 推断基础三和弦/七和弦与附加音。
- 应用自身凭 `kind_text` 可维持文本标签，但标准 MusicXML 往返不保真。

**修复建议**

- 在 `ChordSpec` 或独立结构中保留基础 kind 与 degree 列表；写出 MusicXML 时输出基础 `<kind>` 与对应 `<degree>` 元素。
- 从 `/C:` 文本标签解析已知后缀（如 `add9`、`omit5`、`sus4`、`b5`）回到 `kind` + `degree`，无法拆分的才使用 `kind="other"` + `text`。
- 增加 degree 导入→导出→回读结构断言。

### C3（P2）`_merge_degrees` 按子串去重吞掉 `add1`

**位置**

- `backend/score_trans/domain/parse/xml/harmony.py:86-110`，关键判断在 94 行：`if tok in combined or alt_tok in combined: continue`。

**触发方式与实际结果**

- `C major` 带两个 `<degree>`，顺序为 add11 再 add1：
  - 第 1 个 `tok="add11"` 追加后 `combined="add11"`；
  - 第 2 个 `tok="add1"` 因 `"add1" in "add11"` 为真被跳过；
  - 实测文本为 `/C: w{Cadd11} /`，`add1` 被吞掉。
- 调换顺序（add1 再 add11）时文本为 `/C: w{C(add1,add11)} /`，说明结果依赖 degree 顺序。

**影响**

- 合法 `<degree>` 列表在导入时静默丢失附加音，且同一组 degree 不同顺序结果不同。

**修复建议**

- 使用规范化的精确 token/语义键去重（例如按 `(degree-type, degree-value, degree-alter)` 或归一化标签精确匹配），不要用子串包含判断。
- 保留原有顺序和完整 degree 信息；补充 add1/add11 两种顺序、add2/add12 等前缀关系的测试。

### C4（P2）`degree-type=alter` 生成的 `Cb5` 往返后根音漂移

**位置**

- `backend/score_trans/domain/parse/xml/harmony.py:63-84`：`alter` 类型生成 `f"{mark}{val}"` 作为后缀。
- `backend/score_trans/domain/notation/harmony.py:122-149`：`chord_spec_from_label` 用 `^([A-G])((?:##|bb|#|b)?)(.*)$` 分离根音与后缀。

**触发方式与实际结果**

- MusicXML `<root><root-step>C</root-step></root><kind>major</kind>` 加 `<degree><degree-value>5</degree-value><degree-alter>-1</degree-alter><degree-type>alter</degree-type></degree>`：
  - 导入文本为 `/C: w{Cb5} /`（原意 C 和弦 b5）。
  - `parse_jianpu_score` 重新解析该文本后，`direction_attributes` 变成 `root_step=C, root_alter=-1, kind=other, kind_text=5`，根音从 C 变为 Cb。
  - 再导出 MusicXML 为 `<root-step>C</root-step><root-alter>-1</root-alter><kind text="5">other</kind>`，根音与变化音都改变。

**影响**

- 带 `alter` degree 的和弦在文本往返后根音降半音，后续移调、渲染和导出都会基于错误根音。

**修复建议**

- 为 `alter` degree 生成无歧义显示标签（如 `C(b5)`），或保留结构化根音并在文本解析时优先识别合法后缀（避免把根音后的 `b` 当作根音降号）。
- 统一 `ChordSpec` 到文本标签再解析的往返规则，确保根音与 degree 分离；增加 `alter` 正负变音测试。

### C5（P2）注释、标题、歌词中的 `/C:` 被误报为非法和弦块

**位置**

- `backend/score_trans/domain/parse/measures/chords.py:19-20`：`_CHORD_LINE_RE` 与 `_CHORD_ANY_RE = re.compile(r"/C:")`。
- `backend/score_trans/domain/parse/measures/chords.py:70-79`：没有任何行首 `/C:` 时，`_no_line_chord_block` 在整篇原文里搜索任意 `/C:` 并报错 `diagnostic.chordBlockLine`。
- `chords.py:183-186`：`extract_chord_block` 先按 `_CHORD_LINE_RE` 查找。

**触发方式与实际结果**

以下正文没有真正的行首 `/C:` 和弦块，但均被严格解析拒绝：

- 注释：`1=C\n4/4\n1 2 3 4 |\n// 注释里提到 /C: 和弦` → `JianpuSyntaxError: 第 4 行第 9 列：和弦块 /C: 必须单独写在一行`
- 标题：`title=我的/C:歌\n1=C\n4/4\n1 2 3 4 |` → `第 1 行第 9 列：和弦块 /C: 必须单独写在一行`
- 歌词：`1=C\n4/4\n1 2 3 4 |\n/L: 春 /C: 风 |\n/` → `第 4 行第 7 列：和弦块 /C: 必须单独写在一行`

存在真实行首 `/C:` 块时，注释内联提及 `/C:` 可通过；但 `/L:` 行内出现 `/C:` 仍会触发歌词块尾错误。

**影响**

- 正常文档中在标题、歌词或说明文字提到 `/C:` 字样会被当成立即错误，导致解析/导出/预览失败。

**修复建议**

- `/C:` 块存在性检测与语法诊断改在已掩蔽注释、标题、`/L:` 块等非和弦正文的文本上进行，只把真正的行首 `/C:` 视为块起始。
- 对“孤立 `/C:`”诊断同样跳过非正文区域；增加注释、标题、歌词内包含 `/C:` 文本的合法用例测试。

### C6（P2）桌面 `transposeOctave` 和弦重拼写、漏转多行 `/C:`、跳过带前导空格标签

**位置**

- `desktop/src/renderer/src/utils/jianpuTranspose.ts:145-154`：`transposeOctave` 逐行处理和弦行，调用 `transposeChordLabels(line, direction * 12)`，未传调号。
- `jianpuTranspose.ts:174-206`：`BRACE_CHORD_RE` 捕获原始内容，`transposeChordLabel` 不对标签 `trim()`。
- `jianpuTranspose.ts:252-274`：`transposeChordLabels` 依赖 `findChordBlockRange` 在当前字符串中找到 `/C:` 开头；延续行没有开头。

**触发方式与实际结果**

1. 降号和弦被重拼写为升号：
   - `transposeOctave('/C: {Bb} {Eb} /', 1)` 输出 `/C: {A#} {D#} /`；向下移八度同样输出升号。
   - ±12 个半音不改变音级，却被默认 `targetKey='C'` 的升号拼写改写。

2. 多行 `/C:` 块只处理第一行。输入片段如下：

```text
1=C
4/4
w1 | w1 |
/C: w{Bb} |
w{Eb} /
```

`transposeOctave` 输出中第一行变成 `w{A#} |`，第二行仍是 `w{Eb} /`；而直接对完整多行文本调用 `transposeChordLabels` 会同时得到 `w{A#}` 与 `w{D#}`。

3. 花括号前导空格导致跳过：
   - 后端 `chord_word` 会对花括号内容 `.strip()`，所以 `/C: { Bb add 9 } /` 是合法 Bb 和弦。
   - 桌面 `transposeChordLabels('/C: { Bb } {Bb } /', 12, 'C')` 输出 `/C: { Bb } {A# } /`：只有无前导空格的标签被重拼写，带前导空格的标签原样保留。

**影响**

- 八度移调后和弦降号被改成升号，和同一谱面的其他声部/上下文拼写不一致。
- 多行 `/C:` 块只有首行被处理，块内和弦拼写前后不一致甚至漏转。
- 合法的带空格花括号标签被跳过，桌面端与后端解析/移调行为不一致。

**修复建议**

- 八度移调（±12 半音）不应改变和弦音名拼写：可直接保持 `/C:` 块不变，或根据当前调号传递 `targetKey` 并保持原有变音选择。
- 对全文调用一次 `transposeChordLabels`，不要按行拆开，确保多行块被完整扫描。
- 解析花括号/分数标签时先 `trim()` 再识别根音和低音，并保留原首尾空白；补充 `{ Bb }`、多行块、降号八度移调测试。

### C7（P3）和弦小节边界与 `<offset>` 处理

**位置**

- `backend/score_trans/domain/parse/xml/harmony.py:52-58`：`_position` 用 `start + offset / divisions` 计算位置，未校验小节时长。
- `backend/score_trans/domain/write/jianpu/chord_text.py:37-64`：`_lane_text` 在 `delta <= 0` 时回退 `Fraction(1, 4)`，可能把和弦游标推过小节线。
- `backend/score_trans/domain/parse/measures/chords.py:223-232`：合法性判断为 `start > measure.duration`，允许 `start == measure.duration`。

**触发方式与实际结果**

1. `<offset>` 超过小节时长：
   - 4/4 小节、`divisions=4`、`<harmony>` 带 `<offset>20</offset>`（5 拍）时，导入得到和弦 `start=5`（小节时长为 4）。
   - 写出简谱文本为 `/C: w0 0 {C} /`；用严格解析器重新解析报 `JianpuSyntaxError: 第 5 行第 10 列：和弦起点超出小节范围，请检查拍位与前缀`，导入→文本→导出链断裂。
   - `<offset>16</offset>`（4 拍，恰在小节线）时写出 `/C: w0 {C} /` 可重新解析，但和弦落在小节末尾/小节线处，语义上属于下一小节开头或应拒绝。

2. 和弦恰好写在小节末尾：
   - 文本 `/C: w{C} {G} /` 作用于单个小节 `w1 |` 时，`apply_chords` 接受 `G` 的 `start=4`（等于小节时长 4），将其挂在本小节。
   - 导出 MusicXML 时该和弦出现在最后音符之后的 `<measure>` 末尾；对最后一小节而言位于乐曲结束之后。
   - 中间小节 `. . . {G}` 同样归到前一小节末尾而不是下一小节开头。

**影响**

- 越界 `<offset>` 导入后会在文本写出阶段生成无法通过自身解析器的 `/C:`，破坏往返与后续导出。
- 小节线位置的和弦归属含糊，可能在小节末尾/最后一小节之后生成无效或语义错误的和弦位置。

**修复建议**

- 在 MusicXML 解析或 `apply_chords` 中校验和弦起点必须落在 `[0, measure.duration)` 内；跨越小节线的 `<offset>` 归一化到下一小节起始或发出可定位警告并忽略/钳制。
- 将 `start == measure.duration` 视为越界（或显式转移到下一小节开头）；删除 `_lane_text` 的 `1/4` 兜底或确保它不生成超出小节的 token。
- 增加 `<offset>` 为 0、恰在边界、超过小节时长、负值，以及 `/C:` 和弦落在小节线/末小节的往返测试。

## 已验证正常

- **单分谱中途转调**：`1=C ... 1=G ...` 解析、转调、MIDI（`[60,62,64,65,74,76,78,67]`）正确；`display_score(score, 'E', 'auto')` 重拼写后 MIDI 不变。
- **桌面调号判定常规路径**：初始 C→G、中途插入 `1=G`、重复插入 `1=G` 返回 `transposable`；删除中途调号返回 `key-removed`；删除初始调号返回 `key-removed`；输入未完成 `1=E5` 返回 `unchanged`。
- **单分谱 MusicXML**：`auto` 与固定 `target_key='C'` 均保持绝对 MIDI；单分谱导出→回读 keys、degrees、MIDI 一致。
- **`display_score` 固定调语义**：固定 E 后 `source_key` 保留 C/G、`target_key` 变 E，属于保留源调设计。
- **多小节休止**：同调休止正常折叠；休止区间含调号变化时拒绝折叠；文本 `w0 |*3` 后接 `1=G` 正常写出 `w0 |*3` 与后续调号。
- **既有语义**：MusicXML `target_key="auto"` 跟随 `<key>` 变化、显式 `target_key` 固定目标简谱调并仅警告；`rekey_text` 保持字母和弦不变（实测 `/C: w{C} h{G} /` 不受调号改写影响）；固定调 `display_score` 保留 `source_key` 符合预期。
- **和弦常规路径**：`tests/test_jianpu_chords.py` 56 passed；桌面 `scripts/test-jianpu-chords.mjs` 6 passed；基础 `/C:` 解析、分段、lane、移调、写出与单声部 MusicXML 往返已有覆盖。

## 建议修复顺序

1. **M1**：`rekey_text` 改用文档级解析并修复 `_split_lyric_block`（多分谱/多页中途转调直接失效）。
2. **M2**：MusicXML 声明按分谱隔离（消除多分谱导出回读音级篡改与 OMR 占位拍号污染）。
3. **C1**：补全标准 `<kind>` 映射，修正 `mMaj7` 写出非法值。
4. **M3 / M4 / M5**：处理小节内 `<attributes>`、统一渲染页眉与首小节状态、桌面键判定复用块掩蔽。
5. **C2 / C3 / C4 / C5 / C6**：保留 degree 信息与精确去重、消除 alter 根音漂移、修复 `/C:` 误报与桌面八度移调。
6. **M6 / M7 / C7**：续页调拍提示、解析健壮性、和弦小节边界与 offset 校验。
