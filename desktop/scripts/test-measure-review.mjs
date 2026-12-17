import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const { decide, reviewItem, suggestions, orderMeasures } = load('utils/measureReview.ts')
const { measureBoxes, noteOffsets } = load('utils/reviewImages.ts')

test('only selected identical measures change, even when a later response arrives after an acceptance', () => {
  let text = '🎼 1 2 3 | 1 2 3 :| 1 2 3 |'
  const item = (start, result) => reviewItem({ start, original_text: '1 2 3', result })
  const last = text.lastIndexOf('1')
  const run = { items: [item(text.indexOf('1', 5), '#1 2 5')] }
  const [first, stale] = suggestions(run, text)
  text = decide(run, text, first, true)
  assert.throws(() => decide(run, text, stale, true))
  run.items.push(item(last, '1 4 3'))
  const [reject, accept] = suggestions(run, text)
  text = decide(run, text, accept, true)
  text = decide(run, text, reject, false)
  assert.equal(text, '🎼 1 2 3 | #1 2 3 :| 1 4 3 |')
  assert.equal(run.items[0].result, '#1 2 3')
  assert.deepEqual(suggestions(structuredClone(run), text), [])
  assert.equal(suggestions(run, ' ' + text), null)
})

test('selection uses page, part and valid note anchors, numeric ordering and silent no-op', () => {
  const keys = ['P1:10', 'P2:2', 'P1:1']
  assert.deepEqual(orderMeasures(keys), ['P1:1', 'P2:2', 'P1:10'])
  const elements = keys.map((key, i) => ({
    source_id: 'id' + i, bounds: { x: 10 * i, y: 8, width: 6, height: 7 },
    measure: { part_id: key.split(':')[0], number: key.split(':')[1] },
  }))
  const box = measureBoxes([...elements, { ...elements[2], bounds: elements[0].bounds }])[0]
  assert.equal(box.width, 26 + 16)
  const note = { source_id: 'p1|id2', start_utf16: 43, role: 'note' }
  assert.deepEqual(noteOffsets(box, [note, { ...note, valid: false }, { ...note, source_id: 'p0|id2' }], 1), [43])
  for (const result of ['1']) {
    assert.deepEqual(reviewItem({ start: 0, original_text: '1', result }).changes, [])
  }
})

test('a whole rest selects both barlines despite an incorrectly linked note and slur', () => {
  const measure = { part_id: 'P1', number: '5' }
  const elements = ['NOTEHEAD_BLACK', 'SLUR_BELOW', 'WHOLE_REST'].map((shape, i) => ({
    measure, shape, source_id: String(i), bounds: { x: 103, y: i === 2 ? 150 : 30, width: 10, height: 7 },
  }))
  const rows = [
    { x: 10, y: 10, width: 200, height: 90, part_id: 'P2', number: '2' },
    { x: 10, y: 120, width: 200, height: 60, ...measure },
  ]
  const [box] = measureBoxes(elements, rows)
  assert.deepEqual([box.x, box.y, box.width, box.height], [10, 120, 200, 60])
})

test('Copista uses full barlines across a grand staff and ignores short rest strokes', () => {
  const { fitCopistaBoxes } = load('utils/copistaRegions.ts')
  const elements = [{ source_id: 'a', shape: 'WHOLE_REST', measure: { part_id: 'P1', number: '2' },
    bounds: { x: 300, y: 190, width: 20, height: 12 } }]
  const inspections = [[180, 180, 40], [250, 190, 20], [420, 380, 40]].map(([x, y, height]) =>
    ({ shape: 'barLine_single', bounds: { x, y, width: 6, height } }))
  const map = { positions: [[0, 'P1', 40, 100], [0, 'P1', 40, 200]],
    sheets: [{ width: 800, height: 2000, elements, inspections }] }
  const [box] = fitCopistaBoxes(map, measureBoxes(elements))
  assert.deepEqual([box.x, box.width], [180, 246])
  assert.ok(box.y < 180 && box.y + box.height > 420)
})

test('a single row decision applies multiple changes and preserves surrounding lines', () => {
  const { reviewDisplayRows, decideLine } = load('utils/measureReview.ts')
  const text = '1 2 3 | 4 5 |\n\n6 7 |'
  const run = { items: [
    reviewItem({ start: 0, original_text: '1 2 3', result: '#1 2 5' }),
    reviewItem({ start: 8, original_text: '4 5', result: 'q4 5' }),
    reviewItem({ start: 15, original_text: '6 7', result: '3 2' }),
  ] }
  const [, first] = reviewDisplayRows(text, suggestions(run, text), false)
  assert.equal(first.text, '#1 2 5 | q4 5 |')
  const updated = decideLine(run, text, first.actions, true)
  assert.equal(updated, '#1 2 5 | q4 5 |\n\n6 7 |')
  assert.throws(() => decideLine(run, updated, first.actions, true))
  const [, , , second] = reviewDisplayRows(updated, suggestions(run, updated), false)
  assert.equal(decideLine(run, updated, second.actions, false), updated)
  assert.deepEqual(suggestions(run, updated), [])
})

test('rainbow follows a single measure inside a line and every matching staff', () => {
  const { reviewSegments } = load('utils/measureReview.ts')
  const line = '1 2 |: q3 q4 :| 5 6 |'
  const targets = [9, 12, 103]
  const concurrent = reviewSegments(line, 2, [19, 9, 2, 12])
  assert.equal(concurrent.map(p => p.text).join(''), line)
  assert.deepEqual(concurrent.filter(p => p.active).map(p => p.text), ['1 2', 'q3 q4', '5 6'])
  const parts = reviewSegments(line, 2, targets)
  assert.equal(parts.map(p => p.text).join(''), line)
  assert.deepEqual(parts.filter(p => p.active).map(p => p.text), ['q3 q4'])
  assert.deepEqual(reviewSegments('h1 h2 |', 100, targets).filter(p => p.active).map(p => p.text), ['h1 h2'])
  assert.ok(reviewSegments(line, 50, targets).every(p => !p.active))
})

test('pending suggestions belong to one batch and exact text, and are removed on resolution or deletion', t => {
  const storage = Object.create({
    setItem(key, value) { this[key] = value },
    getItem(key) { return this[key] ?? null },
    removeItem(key) { delete this[key] },
  })
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: storage })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous)
    else delete globalThis.localStorage
  })
  const { savePendingReview, loadPendingReview, saveReviewAttention, loadReviewAttention, clearPendingReviews } = load('utils/pendingReview.ts')
  const text = '1 2 | 3 4 |'
  const run = { items: [reviewItem({ original_text: '3 4', start: 6, result: '5 4' })] }
  savePendingReview(1, text, run)
  saveReviewAttention(1, text, ['P1:2'])
  assert.equal(loadPendingReview(2, text), undefined)
  assert.equal(loadPendingReview(1, '2 1 | 3 4 |'), undefined)
  assert.deepEqual(loadReviewAttention(1, text), ['P1:2'])
  const restored = loadPendingReview(1, text)
  const updated = decide(restored, text, suggestions(restored, text)[0], true)
  assert.equal(updated, '1 2 | 5 4 |')
  savePendingReview(1, updated, restored)
  assert.equal(loadPendingReview(1, text), undefined)
  storage.other = 'keep'
  savePendingReview(1, text, run)
  savePendingReview(2, text, run)
  storage['score-trans:review-queue:1'] = 'queue1'
  storage['score-trans:review-queue:2'] = 'queue2'
  clearPendingReviews(1)
  assert.equal(storage['score-trans:review-queue:1'], undefined)
  assert.equal(storage['score-trans:review-queue:2'], 'queue2')
  assert.equal(loadPendingReview(1, text), undefined)
  assert.ok(loadPendingReview(2, text))
  clearPendingReviews()
  assert.deepEqual(Object.keys(storage), ['other'])
})

test('pending review restores model output containing measure separators', () => {
  const storage = Object.create({
    setItem(key, value) { this[key] = value },
    getItem(key) { return this[key] ?? null },
    removeItem(key) { delete this[key] },
  })
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: storage })
  try {
    const { savePendingReview, loadPendingReview } = load('utils/pendingReview.ts')
    const text = '1 2 | 3 4 |'
    const run = { items: [reviewItem({ original_text: '3 4', start: 6, result: '5 | 4' })] }
    savePendingReview(1, text, run)
    assert.ok(loadPendingReview(1, text))
  } finally {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous)
    else delete globalThis.localStorage
  }
})

test('edits before identical bars rebase pending targets and protect the proposed and queued bars', () => {
  const { editUnlocked, receiveReview, resolveReview } = load('utils/reviewDocument.ts')
  const target = start => ({ key: String(start), offsets: [start], originalOffsets: [start] })
  const doc = { text: '1 2 | 1 2 | 1 2 |', diff: { items: [] }, pending: [target(6), target(12)] }
  const response = start => [{ start, status: 'suggestion', original_text: '1 2', result: '#1 2' }]
  assert.equal(editUnlocked(doc, 0, 1, 'h1'), true)
  assert.equal(editUnlocked(doc, 0, 9, '4'), false)
  assert.equal(editUnlocked(doc, 1, 1, '|'), false)
  assert.equal(editUnlocked(doc, 7, 7, '5'), false)
  assert.equal(receiveReview(doc, doc.pending[0], response(6)), true)
  assert.equal(editUnlocked(doc, 8, 8, '4'), false)
  resolveReview(doc, suggestions(doc.diff, doc.text), true)
  assert.equal(doc.pending[0].offsets[0], 14)
  assert.equal(receiveReview(doc, doc.pending[0], response(6)), false)
  assert.equal(receiveReview(doc, doc.pending[0], response(12)), true)
  assert.equal(editUnlocked(doc, 0, 2, '7'), true)
  resolveReview(doc, suggestions(doc.diff, doc.text), true)
  assert.equal(doc.text, '7 2 | #1 2 | #1 2 |')
})

test('review crop includes ledger lines, clips to page, and rebases note centres without changing the selection', () => {
  const { reviewCrop } = load('utils/reviewImages.ts')
  const box = { x: 20, y: 12, width: 80, height: 40 }
  const rect = reviewCrop(box, { width: 102, height: 200 }, [{ x: 25, y: 14, width: 12, height: 10 }])
  assert.deepEqual(rect, { x: 16, y: 0, width: 86, height: 92, heads: [{ x: 15, y: 19, height: 10 }] })
  assert.equal(box.x, 20)
})

test('partial output enters the diff and unchanged responses produce no edits', () => {
  const { receiveReview } = load('utils/reviewDocument.ts')
  for (const status of ['incomplete', 'clean']) {
    const target = { key: 'P1:1', offsets: [0], originalOffsets: [0] }
    const doc = { text: '1 |', pending: [target], diff: { items: [] } }
    const row = { start: 0, original_text: '1', status }
    if (status === 'incomplete') {
      const partial = { ...doc, pending: [target] }
      assert.equal(receiveReview(partial, target, [{ ...row, result: '2 | 3' }]), true)
      assert.equal(partial.diff.items[0].result, '2 | 3')
    } else {
      assert.equal(receiveReview(doc, target, [{ ...row, result: '2' }]), false)
    }
    assert.equal(receiveReview(doc, target, [{ ...row, result: '1' }]), true)
    assert.deepEqual(doc.diff.items, [])
    assert.equal(doc.pending.length, 0)
  }
})

test('only freshly recognized pages can start review, once and with matching diagnostics', async t => {
  const { reactive, ref, effectScope, nextTick } = await import('vue')
  const syntax = reactive({ validatedText: null, diagnostics: [] })
  const page = { id: 'page', batchId: 'batch' }
  const { useWorkspaceRecognition } = load('stores/workspaceRecognition.ts')
  const recognition = useWorkspaceRecognition(ref('batch'), ref([page]), ref(page))
  const store = reactive({ currentPage: page, ...recognition })
  assert.equal(store.autoReviewEnabled, false)
  const modules = createLoader({
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/syntaxDiagnostics': { useSyntaxDiagnosticsStore: () => syntax },
  })
  const { useWorkspaceBatches } = modules('stores/workspaceBatches.ts')
  const { useRecognitionReview } = modules('composables/useRecognitionReview.ts')
  Object.assign(store, useWorkspaceBatches(ref([page]), ref('batch'), ref(''), ref(false), () => {}).publicState)
  const text = ref('// @page 1\n1 2 |\n// @page 2\n3 4 |')
  const calls = []
  const scope = effectScope()
  t.after(() => scope.stop())
  scope.run(() => useRecognitionReview({
    text, index: ref(0), final: ref(false),
    prepare: () => ({ boxes: ['1', '2'].map(key => ({ key, measureNumber: key })) }),
  }, { enabled: ref(true), locked: ref(false) }, keys => calls.push(keys)))
  const validate = async () => {
    syntax.validatedText = text.value
    syntax.diagnostics = [{ line: 2, measure: '1', severity: 'warning' }, { line: 4, measure: '2', severity: 'error' }]
    await nextTick()
  }
  store.setBatchJianpuText(text.value, false)
  await validate()
  assert.deepEqual(calls, [])
  store.setBatchJianpuText(text.value, false, 'batch', ['page'])
  await validate()
  assert.deepEqual(calls, [])
  store.autoReviewEnabled = true
  store.autoReviewEnabled = false
  store.autoReviewEnabled = true
  await validate()
  assert.deepEqual(calls, [])
  store.setBatchJianpuText(text.value, false, 'batch', ['page'])
  await validate()
  await validate()
  assert.deepEqual(calls, [['1']])
  syntax.validatedText = null
  store.setBatchJianpuText(text.value, false, 'batch', ['page'])
  await nextTick()
  const original = text.value
  for (const value of [original.replace('1 2', '1'), original, '', original]) {
    text.value = value
    store.setBatchJianpuText(value, true)
    await validate()
  }
  store.markBatchJianpuClean()
  await validate()
  assert.deepEqual(calls, [['1']])
})

test('grouped review keeps one gutter cell per displayed line across insertions and deletions', () => {
  const { reviewDisplayRows } = load('utils/measureReview.ts')
  const text = '1 |\n2 |\n3 |\n4 |'
  for (const result of ['1 |\n5 |\n\n6 |\n3 |\n4 |', '1 |\n4 |', '1 |\n5 |\n4 |']) {
    const run = { items: [reviewItem({ start: 0, original_text: text, result })] }
    const entries = suggestions(run, text)
    const rows = reviewDisplayRows(text, entries, true)
    assert.deepEqual(rows.filter(r => r.kind !== 'proposed').map(r => r.lineIndex), [0, 1, 2, 3])
    assert.equal(rows.filter(r => r.kind !== 'original').map(r => r.text).join('\n'), result)
    assert.ok(rows.every(r => !r.text.includes('\n')))
    assert.deepEqual(rows.flatMap(r => r.actions), entries)
  }
})

test('bulk recognition decisions preserve earlier individual decisions', async () => {
  const { ref, nextTick } = await import('vue')
  for (const acceptAll of [true, false]) {
    const text = ref('// @page 1\n1 |\n2 |\n3 |')
    const store = {
      currentBatchId: 'batch',
      currentBatchJianpuPendingPageIds: ['page'],
      currentBatchPages: [{ id: 'page', jianpuText: '4 |\n2 |\n5 |' }],
      get currentBatchJianpuText() { return text.value },
      setBatchJianpuText(value) { text.value = value },
      clearBatchJianpuPendingPages() { this.currentBatchJianpuPendingPageIds = [] },
      setBatchRenderPageFileIds() {},
    }
    const loadCommands = createLoader({
      '../stores/workspace': { useWorkspaceStore: () => store },
      '../stores/settings': { useSettingsStore: () => ({}) },
      '../stores/log': { useLogStore: () => ({}) },
      '../api/convert': {}, '../api/client': {}, '../i18n': { t: key => key },
      'naive-ui': { useMessage: () => ({ success() {} }) },
    })
    const commands = loadCommands('composables/useWorkspaceCommands.ts').useWorkspaceCommands({
      publication: { layoutEditorOpen: ref(false), setFinalSvgFileIds() {} },
      journal: {}, outputErrors: {}, jianpuText: text,
    })
    const first = '// @page 1\n' + (acceptAll ? '1 |' : '4 |')
    commands.applyRecognitionDiffText(first + '\n2 |\n3 |', first + '\n2 |\n5 |')
    await nextTick()
    if (acceptAll) commands.acceptPendingRecognitionResults()
    else commands.rejectPendingRecognitionResults()
    assert.equal(text.value, first + '\n2 |\n' + (acceptAll ? '5 |' : '3 |'))
    assert.equal(commands.recognitionDiff.value, null)
    assert.deepEqual(store.currentBatchJianpuPendingPageIds, [])
  }
})
