import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const { jianpuMeasureIndex } = load('utils/jianpuMeasureIndex.ts')

// ---------------------------------------------------------------------------
// 小节编号金样例：与 tests/test_jianpu_measure_numbering.py 使用完全相同的样例文本。
// 任一侧语义变化时，对应测试应先变红；改动一侧必须同步另一侧。
// 计数真值 = 后端 parse_jianpu_score 的 flush 结果（每小节占 repeat_count 个号）。
// ---------------------------------------------------------------------------

const GOLDEN_HEADER = '1=C\n4/4\n'

function goldenLabels(body) {
  return jianpuMeasureIndex(GOLDEN_HEADER + body).labels.filter(Boolean)
}

test('一行内多个小节按小节线计数并显示区间', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 | 2 3 4 5 |'), ['1-2'])
  assert.deepEqual(goldenLabels('1 2 3 4 | 2 3 4 5 | 3 4 5 6 |'), ['1-3'])
  // 后续行号不再漂移。
  assert.deepEqual(goldenLabels('1 2 3 4 | 2 3 4 5 |\n1 2 3 4 |'), ['1-2', '3'])
})

test('区间标签尊重起始小节号偏移', () => {
  assert.deepEqual(
    jianpuMeasureIndex(GOLDEN_HEADER + '1 2 3 4 | 2 3 4 5 |', 5).labels.filter(Boolean),
    ['5-6'],
  )
})

test('前向反复占多个号，区间随反复数扩张', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 *3 |'), ['1-3'])
  assert.deepEqual(goldenLabels('1 2 3 4 *3 |\n1 2 3 4 |'), ['1-3', '4'])
})

test('后向反复占多个号', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 | *3'), ['1-3'])
  assert.deepEqual(goldenLabels('1 2 3 4 | *3\n1 2 3 4 |'), ['1-3', '4'])
})

test('backward 反复覆盖上一小节的反复次数而非叠加', () => {
  assert.deepEqual(goldenLabels('1 2 *2 | *3'), ['1-3'])
})

test('反复结构中 |: 与 :| 不产生空小节', () => {
  assert.deepEqual(goldenLabels('|: 1 2 3 4 :|'), ['1'])
  // :| 之后紧跟的空小节被吞掉。
  assert.deepEqual(goldenLabels('|: 1 2 3 4 :| | 5 6 7 1 |'), ['1-2'])
})

test('反复之后有新反复或调号、拍号、速度指令时保留空小节编号', () => {
  for (const separator of ['|:', 'tempo=88', '1=D', '3/4']) {
    assert.deepEqual(goldenLabels(`|: 1 2 3 4 :|\n${separator}\n|\n1 2 3 |`), ['1', '2', '3'])
  }
})

test('backward 反复之后的空小节被吞掉', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 :| *2 |'), ['1-2'])
  assert.deepEqual(goldenLabels('1 2 3 4 :| *2 |\n1 2 3 4 |'), ['1-2', '3'])
})

test('非 :|/*N 之后的孤立小节线占一个号（整小节休止）', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 |\n|\n5 6 7 1 |'), ['1', '2', '3'])
})

test('末小节可以没有小节线，标签挂在最后内容行', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 |\n5 6 7 1'), ['1', '2'])
  assert.deepEqual(
    jianpuMeasureIndex(GOLDEN_HEADER + '1 2 3 4 |\n5 6 7 1').pages.map((p) => [
      p.firstMeasureNumber,
      p.lastMeasureNumber,
    ]),
    [[1, 2]],
  )
})

test('小节跨行时换行不产生新小节', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 |\n5 6\n7 1 |'), ['1', '2'])
})

test('行首 AI 小节号标签被剥离', () => {
  assert.deepEqual(goldenLabels('272: 1 2 3 4 |'), ['1'])
})

test('行内注释里的小节线不计数', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 | // 注释 | 不应计数\n5 6 7 1 |'), ['1', '2'])
})

test('行内容错 tempo 不吞掉所在行的小节', () => {
  assert.deepEqual(goldenLabels('1 2 3 4 |\ntempo=80 5 6 7 1 |'), ['1', '2'])
})

test('跳房子是结构标注不占小节号，:| 之后 {N.} | 的空小节被吞掉', () => {
  // 与 tests/test_jianpu_measure_numbering.py 的房子样例一一对应。
  assert.deepEqual(
    goldenLabels('|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1\' 2\' 1\' |'),
    ['1-3'],
  )
  assert.deepEqual(
    goldenLabels('|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} | 7 1\' 2\' 1\' |'),
    ['1-3'],
  )
  // 非 :| 之后的 `{1.} |` 仍按空小节保留为整小节休止，占 1 个号。
  assert.deepEqual(goldenLabels('{1.} | 1 2 3 4 |'), ['1-2'])
})

test('分页分谱：各声部从本页起始号并行编号，页跨度取最大值', () => {
  const text = [
    '// @page 1',
    '// @part 1 name="A"',
    '1 2 3 4 |',
    '1 2 3 4 | 5 6 7 1 |',
    '// @part 2 name="B"',
    '3 4 5 6 |',
    '1 1 1 1 |',
    '// @page 2',
    '// @part 1 name="A"',
    '2 2 2 2 |',
    '// @part 2 name="B"',
    '3 3 3 3 |',
  ].join('\n')

  assert.deepEqual(jianpuMeasureIndex(text).labels, [
    'P1', '', '1', '2-3', '', '1', '2', 'P2', '', '4', '', '4',
  ])
  assert.deepEqual(
    jianpuMeasureIndex(text).pages.map((p) => [
      p.firstMeasureNumber,
      p.lastMeasureNumber,
      p.measureCount,
    ]),
    [[1, 3, 3], [4, 4, 1]],
  )
})

test('超长区间标签截断为 n+', () => {
  const line = '1 | '.repeat(64).trim()
  assert.deepEqual(
    jianpuMeasureIndex(GOLDEN_HEADER + line, 1000).labels.filter(Boolean),
    ['1000+'],
  )
  // 3 字符区间不截断；4 字符区间（如 "10-1"）截断。
  assert.deepEqual(
    jianpuMeasureIndex(GOLDEN_HEADER + '1 2 3 4 | 2 3 4 5 |', 100).labels.filter(Boolean),
    ['100+'],
  )
  assert.deepEqual(
    jianpuMeasureIndex(GOLDEN_HEADER + '1 2 3 4 | 2 3 4 5 |', 9).labels.filter(Boolean),
    ['9-10'],
  )
})

test('multi-line lyric blocks do not advance measure numbers and mask cleanly', async () => {
  const text = '1 2 3 4 | 5 6 7 1 |\n/L: 一 二 三 四 |\n五 六 七 一/\n'

  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-2', '1', '2', ''])
  assert.equal(jianpuMeasureIndex(text).pages.reduce((total, page) => total + page.measureCount, 0), 2)

  const syntax = load('utils/jianpuSyntax.ts')
  assert.deepEqual([...syntax.lyricBlockLineIndexes(text)], [1, 2])
  const masked = syntax.maskJianpuLyricBlocks(text)
  assert.equal(masked.split('\n').length, text.split('\n').length)
  assert.ok(!masked.includes('一') && !masked.includes('五'))
})

test('lyric gutter labels follow per-line covered measure ranges', () => {
  // 用户示例：歌词第 1 行覆盖 3 小节，后续行各 1 小节。
  const text = '1 | 2 | 3 | 4 | 5 |\n/L: a b | c d | e |\nf |\ng/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-5', '1-3', '4', '5', ''])
})

test('lyric gutter labels use repeat-weighted display numbers like the body', () => {
  // 前向反复：小节 1 占 2 个号（1-2），小节 2 占 3 个号（3-5）。
  const text = '1 2 3 4 *2 | 5 6 7 1 *3 |\n/L: a b | c d/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-5', '1-5', ''])
})

test('lyric gutter labels let content lines join their open measure', () => {
  // 跨行小节：内容行与闭合行都计入该小节。
  const text = '1 | 2 | 3 |\n/L: a | b\nc | d/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-3', '1-2', '2-3', ''])
})

test('lyric gutter labels cover lines without any bar separator', () => {
  // 整段歌词不写 `|`：每个内容行都显示当前小节号；`/L:` 前缀行与
  // 结束符独占行无内容，不显示标签。
  const text = '1 | 2 | 3 |\n/L:\n春 眠\n处处闻啼鸟\n/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-3', '', '1', '1', '', ''])
})

test('lyric gutter labels ignore & lanes and count empty measures', () => {
  assert.deepEqual(
    jianpuMeasureIndex('1 | 2 |\n/L: a & b | c & d/\n').labels,
    ['1-2', '1-2', ''],
  )
  assert.deepEqual(
    jianpuMeasureIndex('1 | 2 | 3 |\n/L: a || b/\n').labels,
    ['1-3', '1-3', ''],
  )
})

test('lyric gutter labels handle truncated and overflowing lyrics gracefully', () => {
  // 截断：歌词只覆盖前 2 个小节。
  assert.deepEqual(
    jianpuMeasureIndex('1 | 2 | 3 | 4 | 5 |\n/L: a | b/\n').labels,
    ['1-5', '1-2', ''],
  )
  // 溢出（非法文档）：超出谱面的小节行不显示标签，不崩溃。
  assert.deepEqual(
    jianpuMeasureIndex('1 |\n/L: a | b\nc/\n').labels,
    ['1', '1', '', ''],
  )
  // 未闭合块（非法文档）：尽力扫描到文末。
  assert.deepEqual(
    jianpuMeasureIndex('1 | 2 |\n/L: a | b\n').labels,
    ['1-2', '1-2', ''],
  )
})

test('lyric gutter labels respect the initial measure number', () => {
  assert.deepEqual(
    jianpuMeasureIndex('1 | 2 |\n/L: a | b/\n', 5).labels,
    ['5-6', '5-6', ''],
  )
})

test('lyric gutter labels work in documents with explicit part markers', () => {
  // @part 标记行会触发空 finishPart，不能影响 measureSpans 的首声部收集。
  const text = '// @page 1 name="p1.png"\n// @part 1 name="Voice"\ntempo=120\n1=C\n2/4\nq5 q6 q7 |\nq5 q6 q7 |\n\n/L:1 2 3|\n 3 5 4|\n/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['P1', '', '', '', '', '1', '2', '', '1', '2', '', ''])
})

test('lyric gutter labels match across multi-part documents', () => {
  const single = '1 | 2 |\n/L: a | b/\n'
  const multi = '// @part 1 name="a"\n1 | 2 |\n// @part 2 name="b"\n3 | 4 |\n/L: a | b/\n'
  assert.deepEqual(jianpuMeasureIndex(single).labels, ['1-2', '1-2', ''])
  assert.deepEqual(
    jianpuMeasureIndex(multi).labels,
    ['', '1-2', '', '1-2', '1-2', ''],
  )
})

test('lyric block range skips // comment markers when unterminated', async () => {
  const syntax = load('utils/jianpuSyntax.ts')
  const unterminated = syntax.findLyricBlockRange('1 2 |\n/L: 一 二\n// 注释\n')
  assert.ok(unterminated.end < unterminated.start)
  const terminated = syntax.findLyricBlockRange('1 2 |\n/L: 一 二 |\n三 四/\n')
  assert.equal('1 2 |\n/L: 一 二 |\n三 四/\n'[terminated.end], '/')
})

for (const example of JSON.parse(fs.readFileSync(new URL('../../tests/fixtures/jianpu-pages.json', import.meta.url)))) {
  test(example.name, () => {
    assert.deepEqual(jianpuMeasureIndex(example.text).pages.map(page => page.measureCount), example.counts)
    assert.deepEqual(jianpuMeasureIndex(example.text).labels, example.labels)
  })
}
