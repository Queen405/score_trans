# 试听、MIDI 与谱面定位

[文档目录](README.md) · [简谱语法](jianpu-syntax.md) · [预览与局部编辑](live-preview.md)

## 反复时为什么光标会回跳

播放进度按实际演奏时间前进，谱面高亮按原谱位置移动。例如下面的 A、B 两个小节各写一次，听到的顺序为 A、B、A、B、C。进度条到第三个演奏小节时，高亮回到 A。

```jianpu
1=C
4/4
|: 1 2 3 4 | // A
5 6 7 1' :| // B
3 2 h1 ||   // C
```

各分谱共用反复顺序。同一结束位置声明了冲突的反复次数时，要先统一次数。跳房子按当前遍数选择。谱面里没有可用的结束结构时，先对照[曲式写法](jianpu-syntax.md)检查反复起止。

## 某个声部到下一页才进入

分谱按名称和谱表编号对齐。同名同谱表有多份时，会用可用的 MusicXML 分谱 ID 和出现顺序区分。若两个乐器都被写成 `Voice`，建议核对并给它们取不同的名称，在后续页面沿用同名。

例如两页各有一个 4/4 小节，第一页只有钢琴，第二页加入人声。简谱排版、MIDI 与 MusicXML 导出会给人声保留第一小节的静默。正文保持原样，自动补出的休止没有可编辑的源码区间。若同一页中已经写出的两个分谱小节数不同，仍需根据诊断检查遗漏的小节线或休止。

## 试听与导出的区别

- 试听请求在 `POST /export/midi-text` 中设置 `playback_preview`。有可恢复局部错误时，当前小节的错误声线静音，其他合法声线继续演奏。响应中的 `muted_lanes` 说明受影响的位置。
- 如果小节边界、拍号、速度或反复关系无法可靠恢复，或者整首没有可发声事件，试听仍会失败。正式导出需要修复错误。
- 微分音无法按当前 MIDI 音高方案准确写出。需要保留音高时使用 MusicXML。演奏记号的视觉呈现也不保证有对应的音色模拟。
- 播放器支持 0.5、0.8、1、1.5 和 2 倍速。改变倍率时保留当前谱面位置和曲内变速比例。修改正文后需要重新生成播放数据。

## 定位标记

第一轨的 MIDI marker 文本以 `score-trans-playback:` 开头，后接 JSON。读取时先累计 delta tick 得到演奏位置，使用文件头给出的 PPQ。`score_tick` 表示未展开反复的谱面位置。

| `kind` | 关键字段 | 使用方式 |
| --- | --- | --- |
| `document` | `version`、`source_kind`、`text_hash` | tick 0，版本 2。文本来源记录原始 UTF-8 正文的 SHA-256，乐谱来源的哈希为空 |
| `measure` | `score_tick`、`end_tick`、`source_index` | 每次进入小节记录一次，给出演奏区间和原谱小节索引 |
| `onset` | `score_tick`、`score_group`、`ranges`、`events` | 把同一演奏时刻的起音关联到谱面音符组与文本事件 |

一个 `events` 元素含 `event_id`、`part_index`、`staff`、`voice`、`end_tick` 和 `ranges`。活动区间含起始 tick、不含结束 tick。不同声线可以同时起音并分别结束。同一个和弦保留一个文本事件。反复后的每次访问有自己的事件身份。

对当前小节，谱面位置等于 `score_tick + 当前演奏 tick - 小节 marker 的 tick`。跨小节持续的音符要从自己的起音位置查表。文本区间中的 `start` 与 `end` 使用完整提交文本的 UTF-16 偏移。MusicXML 来源缺少可信正文范围时，区间可以为空。

## 播放状态

后端的[时间轴](../backend/score_trans/services/export/midi_timeline.py)、[定位标记](../backend/score_trans/services/export/midi_markers.py)和[轨道写出](../backend/score_trans/services/export/midi_writer.py)按同一演奏顺序工作。

桌面端的[来源映射](../desktop/src/renderer/src/utils/midiSourceMap.ts)校验标记，[曲目索引](../desktop/src/renderer/src/utils/midiTimeline.ts)从原速时间查询最近起音与所有仍在发声的事件。定位数据损坏或正文摘要失配时，关闭不可靠的定位。拖动和循环回跳会重建活动集合。停止或卸载会清除高亮，换谱后旧加载请求不能重新启动播放。

跨语言回归见 [MIDI 定位测试](../desktop/scripts/test-midi-source-map.mjs)、[容错试听](../tests/test_playback_recovery.py)和[反复播放](../tests/test_repeat_playback.py)。音频调度模拟测试之外，仍需在桌面程序中实际听一次变速、跳转和停止。
