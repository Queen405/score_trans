import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const { diagnosticMeasure, diagnosticMeasureSource } = load('utils/diagnosticMeasure.ts')
const utils = load('utils/jianpuPageSections.ts')
const { jianpuMeasureIndex } = load('utils/jianpuMeasureIndex.ts')

test('multi-measure rest counts its full span in the editor gutter and lyric positions', () => {
  const text = '4/4\nw0 |*8\n1 2 3 4 |\n/L: | | | | | | | |\nLa/'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['', '1-8', '9', '1-8', '9'])
})

test('diagnostic location distinguishes the same measure number in separate voices and source pages', () => {
  const text = 'title=🎵\r\n// @page 1\r\n// @part 1\r\n1 2 3 4 |\r\n// @part 2\r\n5 6 7 |\r\n// @page 2\r\n// @part 1\r\n3 3 3 |'
  const sections = utils.parseJianpuPageSections(text)
  const sources = diagnosticMeasureSource(text, 1)
  const measures = ['1 2 3 4 |', '5 6 7 |', '3 3 3 |'].map((notes, index) => {
    const pageIndex = index === 2 ? 1 : 0
    const start = sections[pageIndex].body.indexOf(notes)
    return {
      source_page_index: pageIndex, source_start: start, source_end: start + notes.length,
      part_index: index === 1 ? 1 : 0, measure_number: 1,
    }
  })
  for (const [index, notes] of ['1 2 3 4 |', '5 6 7 |', '3 3 3 |'].entries()) {
    const start = text.indexOf(notes)
    const range = { measure: '1', start: sources.offset(start), end: sources.offset(start + notes.length) }
    assert.equal(diagnosticMeasure(range, measures, sources.range), measures[index])
  }
  assert.equal(diagnosticMeasure({ measure: null, start: 0, end: 100 }, measures, sources.range), null)
})

test('diagnostic ranges use exclusive boundaries and avoid ambiguous matches', () => {
  const before = { start: 8, end: 12 }
  const after = { start: 12, end: 20 }
  const range = { measure: '2', start: 12, end: 12 }
  assert.equal(diagnosticMeasure(range, [before, after], box => box), after)
  assert.equal(diagnosticMeasure(range, [after, { ...after }], box => box), null)
})

test('live page-marker helpers tolerate every character-typing intermediate', () => {
  const prefixes = ['/', '//', '// ', '// @', '// @p', '// @pa', '// @pag', '// @page', '// @page ']
  for (const text of prefixes) {
    assert.doesNotThrow(() => utils.hasLiveJianpuPageMarkers(text), text)
    assert.doesNotThrow(() => jianpuMeasureIndex(text).labels, text)
    assert.doesNotThrow(() => jianpuMeasureIndex(text).pages, text)
    assert.equal(utils.hasLiveJianpuPageMarkers(text), false, text)
  }

  assert.throws(
    () => utils.parseJianpuPageMarker('// @page'),
    /无效的分页标记/,
    'strict parsing must still reject an incomplete persisted marker',
  )
  assert.throws(() => utils.hasJianpuPageMarkers('// @page'), /无效的分页标记/)
  assert.equal(utils.hasLiveJianpuPageMarkers('// @page 1'), true)
})

test('page sections preserve comments and blank lines', () => {
  const text = utils.composeJianpuPageText([
    {
      inputFileName: '第一页.png',
      jianpuText: '1=C\n\n// 注释\n1 2 3 4 |',
    },
    {
      inputFileName: '第二页.png',
      jianpuText: '5 6 7 1 |\n',
    },
  ])
  const sections = utils.parseJianpuPageSections(text)

  assert.equal(sections.length, 2)
  assert.equal(sections[0].body, '1=C\n\n// 注释\n1 2 3 4 |')
  assert.equal(sections[1].body, '5 6 7 1 |\n')
  assert.equal(sections[0].inputFileName, '第一页.png')
  assert.equal(sections[1].inputFileName, '第二页.png')
})

test('page section body offsets locate the second page body in UTF-16 coordinates', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: '第一页.png', jianpuText: '1=C\n1 2 |' },
    { inputFileName: '第二页.png', jianpuText: '1=G\n7 1 |' },
  ])
  const sections = utils.parseJianpuPageSections(text)
  const offset = utils.jianpuPageSectionBodyOffset(text, sections, 1)

  assert.equal(text.slice(offset, offset + 3), '1=G')
  assert.equal(text.slice(offset).indexOf('7'), 4)
})

test('page section body offsets preserve lone CR line endings', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n1 2 |' },
    { inputFileName: 'p2.png', jianpuText: '1=G\n7 1 |' },
  ]).replaceAll('\n', '\r')
  const sections = utils.parseJianpuPageSections(text)
  const offset = utils.jianpuPageSectionBodyOffset(text, sections, 1)

  assert.equal(text.slice(offset, offset + 3), '1=G')
})

test('history restore rebuilds a stale marker-only batch from completed pages', () => {
  const initialPages = [
    { inputFileName: 'p1.png', jianpuText: '' },
    { inputFileName: 'p2.png', jianpuText: '' },
  ]
  const staleBatchText = utils.composeJianpuPageText(initialPages)
  const completedPages = [
    { inputFileName: 'p1.png', jianpuText: '1 2 |' },
    { inputFileName: 'p2.png', jianpuText: '3 4 |' },
  ]

  const restored = utils.restoreJianpuPageText(staleBatchText, completedPages)

  assert.deepEqual(
    utils.parseJianpuPageSections(restored).map((section) => section.body),
    ['1 2 |', '3 4 |'],
  )
})

test('history restore preserves non-empty batch edits over page snapshots', () => {
  const editedBatchText = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '6 6 |' },
    { inputFileName: 'p2.png', jianpuText: '' },
  ])
  const restored = utils.restoreJianpuPageText(editedBatchText, [
    { inputFileName: 'p1.png', jianpuText: '1 2 |' },
    { inputFileName: 'p2.png', jianpuText: '3 4 |' },
  ])

  assert.equal(restored, editedBatchText)
})

test('recognized batch adds one default tempo before all page markers', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n4/4\n1 2 3 4 |' },
    { inputFileName: 'p2.png', jianpuText: '1=C\n4/4\n5 6 7 1 |' },
  ])

  const normalized = utils.ensureRecognizedTempoHeader(text)

  assert.equal(normalized.startsWith('tempo=120\n// @page 1'), true)
  assert.equal(normalized.match(/^tempo=/gm)?.length, 1)
})

test('recognized batch keeps an explicit initial tempo', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: 'tempo=96\n1=C\n4/4\n1 2 3 4 |' },
  ])

  assert.equal(utils.ensureRecognizedTempoHeader(text), text)
})

test('only the first recognized page receives the default tempo header', () => {
  const text = '1=C\n4/4\n1 2 3 4 |'

  assert.equal(utils.ensureRecognizedPageTempoHeader(text, 0), `tempo=120\n${text}`)
  assert.equal(utils.ensureRecognizedPageTempoHeader(text, 1), text)
})

test('recognized batch defaults the start but preserves a later page tempo', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n4/4\n1 2 3 4 |' },
    { inputFileName: 'p2.png', jianpuText: '1=C\n4/4\ntempo=80\n5 6 7 1 |' },
  ])

  const normalized = utils.ensureRecognizedTempoHeader(text)

  assert.equal(normalized.startsWith('tempo=120\n'), true)
  assert.equal(normalized.includes('tempo=80\n5 6 7 1 |'), true)
})

test('recognized multipart batch puts the single default after the first part marker', () => {
  const text = [
    '// @page 1',
    '// @part 1 name="A"',
    '1=C',
    '4/4',
    '1 2 3 4 |',
    '// @part 2 name="B"',
    '1=C',
    '4/4',
    '5 6 7 1 |',
  ].join('\n')

  const normalized = utils.ensureRecognizedTempoHeader(text)

  assert.equal(normalized.startsWith('// @page 1\n// @part 1 name="A"\ntempo=120\n'), true)
  assert.equal(normalized.match(/^tempo=/gm)?.length, 1)
})

test('resetting the first page restores the recognized default tempo', () => {
  const recognized = utils.ensureRecognizedTempoHeader(utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n4/4\n1 2 3 4 |' },
    { inputFileName: 'p2.png', jianpuText: '1=C\n4/4\n5 6 7 1 |' },
  ])).replace('tempo=120', 'tempo=80')

  const reset = utils.ensureRecognizedTempoHeader(utils.replaceJianpuSectionBody(
    recognized,
    0,
    '1=C\n4/4\n1 2 3 4 |',
    { inputFileName: 'p1.png' },
  ))

  assert.equal(reset.includes('tempo=80'), false)
  assert.equal(reset.match(/^tempo=120$/gm)?.length, 1)
})

test('measure ranges continue across pages', () => {
  const text = utils.composeJianpuPageText([
    { jianpuText: '1 2 |\n3 4 |' },
    { jianpuText: '5 6 | *3' },
  ])
  const summaries = jianpuMeasureIndex(text).pages

  assert.deepEqual(
    summaries.map((summary) => [
      summary.firstMeasureNumber,
      summary.lastMeasureNumber,
      summary.measureCount,
    ]),
    [[1, 2, 2], [3, 5, 3]],
  )
})

test('measure ranges honor a custom batch starting number', () => {
  const text = utils.composeJianpuPageText([
    { jianpuText: '1 2 |' },
    { jianpuText: '3 4 |' },
  ])

  assert.deepEqual(
    jianpuMeasureIndex(text, 5).pages.map((summary) => [
      summary.firstMeasureNumber,
      summary.lastMeasureNumber,
    ]),
    [[5, 5], [6, 6]],
  )
  assert.deepEqual(
    jianpuMeasureIndex(text, 5).labels.filter(Boolean),
    ['P1', '5', 'P2', '6'],
  )
})

test('multi-part page ranges count shared measure slots only once', () => {
  const firstPage = [
    '// @part 1 name="高音"',
    '1=C',
    '4/4',
    '1 |',
    '2 |',
    '// @part 2 name="低音"',
    '1=C',
    '4/4',
    '5 |',
    '6 |',
  ].join('\n')
  const secondPage = [
    '// @part 1 name="高音"',
    '1=C',
    '4/4',
    '3 |',
    '4 |',
    '// @part 2 name="低音"',
    '1=C',
    '4/4',
    '7 |',
    "1' |",
  ].join('\n')
  const text = utils.composeJianpuPageText([
    { jianpuText: firstPage },
    { jianpuText: secondPage },
  ])

  assert.deepEqual(
    jianpuMeasureIndex(text).pages.map((summary) => [
      summary.firstMeasureNumber,
      summary.lastMeasureNumber,
      summary.measureCount,
    ]),
    [[1, 2, 2], [3, 4, 2]],
  )
})

test('gutter labels show page markers and continuous measure numbers', () => {
  const text = utils.composeJianpuPageText([
    { jianpuText: '1 2 |' },
    { jianpuText: '// 普通注释\n3 4 |' },
  ])

  assert.deepEqual(
    jianpuMeasureIndex(text).labels.filter(Boolean),
    ['P1', '1', 'P2', '2'],
  )
})

test('lyric block lines show their covered measure numbers and never advance the score', () => {
  const text = '1 2 3 4 | 5 6 7 1 |\n/L: 春 眠 | 晓 闻/\n'
  assert.deepEqual(jianpuMeasureIndex(text).labels, ['1-2', '1-2', ''])
  assert.equal(jianpuMeasureIndex(text).pages.reduce((total, page) => total + page.measureCount, 0), 2)
})

test('removing a page removes its body and renumbers following markers', () => {
  const text = utils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1 |' },
    { inputFileName: 'p2.png', jianpuText: '2 |' },
    { inputFileName: 'p3.png', jianpuText: '3 |' },
  ])
  const updated = utils.removeJianpuPageSection(text, 1)
  const sections = utils.parseJianpuPageSections(updated)

  assert.deepEqual(sections.map((section) => section.body), ['1 |', '3 |'])
  assert.deepEqual(sections.map((section) => section.pageIndex), [0, 1])
  assert.match(updated, /\/\/ @page 2 name="p3\.png"/)
})
