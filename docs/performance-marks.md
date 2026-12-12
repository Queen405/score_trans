# 演奏记号索引

[文档目录](README.md) · [简谱语法](jianpu-syntax.md) · [视觉检查](../tools/mark_review/README.md)

在「语法」的演奏技巧区选择乐器，按名称或写法搜索。下表按类别列出[记号目录](../backend/score_trans/domain/mark_catalog.py)中的规范写法。乐器列按应用实际展示的目录列出。通用项也可以在各乐器目录中找到。

## 读表方法

- 写法一栏是可插入小节的片段。先在谱头指定乐器，如 `instrument=guzheng`。单音示例可以换成其他合法音高。
- “整小节”栏给出小节开头的简写。短横线表示该记号只按单次使用，不提供整小节简写。
- 同一记号在不同乐器中可能有不同名称。例如 `^l` 在二胡中表示颤弓，在阮中表示轮指，在古筝中表示摇指。
- 和弦目标要写出两个或更多和弦音。连线滑音放在起止音之间。长颤音、倚音和力度的组合写法见[简谱语法](jianpu-syntax.md)。

```jianpu
instrument=guzheng
1=D
4/4
^py [1+3+5] 6 ^sm [2+5] 1 |
(^l) 1 2 3 4 |
```

## 发音

| 记号 ID | 名称 | 写法 | 乐器 | 整小节 |
| --- | --- | --- | --- | --- |
| `accent` | 重音 | `^> 1` | 通用 | `(^>)` |
| `marcato` | 倍重音 | `^bz 1` | 通用 | — |
| `tenuto` | 保持 | `^- 1` | 通用 | — |
| `staccato` | 断音、顿弓（跳弓） | `^. 1` | 通用 | `(^.)` |
| `staccatissimo` | 短断音 | `^! 1` | 通用 | — |
| `trill-mark` | 颤音 | `^r 1` | 通用 | `(^r)` |
| `fermata` | 延音记号 | `^f 1` | 通用 | `(^f)` |
| `breath-mark` | 间歇记号 | `^jx 1` | 二胡 | — |

## 装饰音

| 记号 ID | 名称 | 写法 | 乐器 | 整小节 |
| --- | --- | --- | --- | --- |
| `turn` | 回音 | `^t 1` | 通用 | — |
| `inverted-turn` | 逆回音 | `^t' 1` | 通用 | — |
| `tremolo` | 颤弓（抖弓）、轮指、摇指 | `^l 1` | 二胡、阮、古筝 | `(^l)` |
| `upper-trill` | 上颤音 | `^sc 1` | 二胡 | — |
| `lower-trill` | 下颤音 | `^xc 1` | 二胡 | — |

## 演奏技法

| 记号 ID | 名称 | 写法 | 乐器 | 整小节 |
| --- | --- | --- | --- | --- |
| `down-bow` | 拉弓（出弓） | `^lg 1` | 二胡 | — |
| `up-bow` | 推弓（入弓） | `^tg 1` | 二胡 | — |
| `throw-bow` | 抛弓 | `^pg 1` | 二胡 | — |
| `fingering-1` | 1 指 | `^1 1` | 二胡 | — |
| `fingering-2` | 2 指 | `^2 1` | 二胡 | — |
| `fingering-3` | 3 指 | `^3 1` | 二胡 | — |
| `fingering-4` | 4 指 | `^4 1` | 二胡 | — |
| `natural-harmonic` | 自然泛音、泛音 | `^zr 1` | 二胡、阮、古筝 | — |
| `artificial-harmonic` | 人工泛音 | `^rg 1` | 二胡 | — |
| `pluck` | 弹弦、拨弦 | `^bx 1` | 二胡 | — |
| `scoop` | 上滑音 | `^sh 1` | 二胡、古筝 | — |
| `plop` | 下滑音 | `^xh 1` | 二胡、古筝 | — |
| `finger-pad-slide` | 垫指滑音 | `^dh 1` | 二胡 | — |
| `doit` | 大上滑音 | `^ds 1` | 二胡 | — |
| `falloff` | 大下滑音 | `^dx 1` | 二胡 | — |
| `lower-return-slide` | 下回转滑音 | `^hx 1` | 二胡 | — |
| `upper-return-slide` | 上回转滑音 | `^hs 1` | 二胡 | — |
| `open-string` | 空弦 | `^kx 1` | 二胡 | — |
| `inner-string` | 内弦 | `^nx 1` | 二胡 | — |
| `outer-string` | 外弦 | `^wx 1` | 二胡 | — |
| `hook-string` | 勾弦 | `^gx 1` | 二胡 | — |
| `guzheng-sweep-tremolo` | 扫摇 | `^sy 1` | 古筝 | — |
| `string-sweep` | 扫弦 | `^sx 1` | 阮、古筝 | — |
| `guzheng-double-tuo` | 双托 | `^st [1+3+5]` | 古筝 | — |
| `guzheng-double-mo` | 双抹 | `^sm [1+3+5]` | 古筝 | — |
| `arpeggio` | 琶音 | `^py [1+3+5]` | 阮、古筝 | — |
| `ascending-arpeggio` | 上行琶音 | `^pys [1+3+5]` | 阮、古筝 | — |
| `reverse-arpeggio` | 逆琶音 | `^pyx [1+3+5]` | 阮、古筝 | — |
| `guzheng-board-front-flower` | 花指板前花 | `^bq 1` | 古筝 | — |
| `guzheng-on-beat-flower` | 花指正板花 | `^zb 1` | 古筝 | — |
| `guzheng-ascending-scrape` | 上行刮奏 | `^sg 1` | 古筝 | — |
| `guzheng-descending-scrape` | 下行刮奏 | `^xg 1` | 古筝 | — |
| `guzheng-vibrato` | 颤音 | `^cy 1` | 古筝 | — |
| `guzheng-ornament-up-slide` | 装饰音上滑音 | `^zs 1` | 古筝 | — |
| `guzheng-ornament-down-slide` | 装饰音下滑音 | `^zx 1` | 古筝 | — |

## 跨音记号

| 记号 ID | 名称 | 写法 | 乐器 | 整小节 |
| --- | --- | --- | --- | --- |
| `continuous-slide` | 连线滑音、滑音、有时值滑音 | `3 ^lh 5` | 二胡、阮、古筝 | — |

## 从标记查实现

[演奏法查询](../backend/score_trans/domain/performance_marks.py)筛选乐器可用项。[排版](../backend/score_trans/services/render/engraving/mark_layout.py)决定位置，[绘制](../backend/score_trans/services/render/engraving/mark_graphics.py)选择字形或路径。修改目录后，同步检查本表、应用内帮助和[演奏记号测试](../tests/test_performance_mark_render.py)。
