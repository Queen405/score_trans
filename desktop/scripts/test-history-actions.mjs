import { createLoader } from './lib/load-source.mjs'
import assert from 'node:assert/strict'
import test from 'node:test'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'
import { deferred, settle, convertViewFunction } from './lib/history-fixture.mjs'
import { computed, effectScope, nextTick, reactive, ref, watch } from 'vue'

test('single-clicking a batch name starts expansion immediately', () => {
  const opened = []
  const click = convertViewFunction('handleHistoryBatchNameClick', {
    expandedBatchId: ref(null),
    lastHistoryBatchNameClick: null,
    restoreSelection: 0,
    toggleBatchExpand: async (id) => { opened.push(id) },
  })

  click({ detail: 1 }, { id: 8 })
  assert.deepEqual(opened, [8])
})

test('render page selection belongs to the open batch', async (t) => {
  const store = reactive({
    currentBatchId: 'batch-a',
    currentBatchRenderPageFileIds: ['a-1', 'a-2'],
    currentBatchJianpuText: '',
  })
  const finalRenderPageIndex = ref(0)
  const isViewingFinal = ref(false)
  const finalSvgFileIds = ref([])
  const savedPages = new Map()
  const scope = effectScope()
  t.after(() => scope.stop())
  const openRender = scope.run(() => convertViewFunction('activateRenderView', {
    store, watch, finalRenderPageIndex, isViewingFinal, finalSvgFileIds,
    lastPreviewRenderRevision: null,
    loadRenderPageIndex: (batchId) => savedPages.get(batchId) ?? null,
    saveRenderPageIndex: (batchId, index) => savedPages.set(batchId, index),
    ocrEditedRenderIds: ref(null),
    liveCursorOffset: ref(0),
    layoutEditorOpen: ref(false),
    syntaxStore: { resetForDocument(text) { assert.equal(text, store.currentBatchJianpuText) } },
    errorLine: ref(-1),
    cachedMeasureIndexes: new Map(),
    restoredMeasurePreviews: new Map(),
    measureIndex: ref(null),
    currentHistoryBatchId: () => null,
    measureJournal: ref(null),
    initialMeasureNumber: ref(1),
    loadInitialMeasureNumber: () => 1,
    jianpuText: ref(''),
  }, ['setFinalSvgFileIds'], ['() => store.currentBatchId', 'finalRenderPageIndex']))

  openRender()
  finalRenderPageIndex.value = 1
  await nextTick()
  assert.equal(savedPages.get('batch-a'), 1)

  store.currentBatchId = 'batch-b'
  store.currentBatchRenderPageFileIds = ['b-1', 'b-2']
  await nextTick()
  assert.equal(finalRenderPageIndex.value, 0)
  openRender()
  await nextTick()
  assert.equal(finalSvgFileIds.value[finalRenderPageIndex.value], 'b-1')

  store.currentBatchId = 'batch-a'
  store.currentBatchRenderPageFileIds = ['a-1', 'a-2']
  await nextTick()
  openRender()
  assert.equal(finalSvgFileIds.value[finalRenderPageIndex.value], 'a-2')
})

test('applying a layout uses the viewed measure instead of the draft page', async () => {
  const anchor = { part_index: 0, index: 14, source_page_index: 0 }
  const finalRenderPageIndex = ref(1)
  const layoutPreviewPageIndex = ref(0)
  const layoutEditorSessionId = ref('batch-a:1')
  const preview = {
    pages: [
      { svg_file_id: 'new-1', measure_boxes: [{ ...anchor, index: 0 }] },
      { svg_file_id: 'new-2', measure_boxes: [{ ...anchor, index: 7 }] },
      { svg_file_id: 'new-3', measure_boxes: [anchor] },
    ],
  }
  const source = ref('1=C\n4/4\n1 2 3 4 |')
  const saved = []
  const revealed = []
  const apply = convertViewFunction('applyLayoutEditor', {
    store: { currentBatchId: 'batch-a' },
    canApplyLayout: ref(true),
    layoutDraft: ref(makeLayoutConfig()),
    layoutEditorBaseline: ref({ fileIds: ['old-1', 'old-2'], ocrTexts: [] }),
    layoutEditorSessionId,
    jianpuText: source,
    svgPreviewRef: ref({
      firstVisibleMeasure: () => anchor,
      revealMeasure: (fileId, box) => revealed.push([fileId, box]),
    }),
    currentRenderMeasureBoxes: ref([]),
    finalRenderPageIndex,
    layoutApplying: ref(false),
    layoutDraftMode: ref('override'),
    cloneJianpuLayoutConfig: (layout) => ({ ...layout }),
    layoutPreviewRequired: ref(true),
    layoutPreviewResponse: ref(preview),
    renderResponsePageIds: (pages) => pages.map((page) => page.svg_file_id),
    renderResponsePageOcrTexts: () => [],
    layoutDraftKey: ref('new-layout'),
    workspacePersistence: {
      async saveRenderState(_store, batchId, state) {
        saved.push([batchId, state])
        return true
      },
    },
    setFinalSvgFileIds: () => {},
    isViewingFinal: ref(true),
    closeLayoutEditor: () => { layoutEditorSessionId.value = null },
    playbackPosition: ref({ tick: -1 }),
    finalSvgFileId: { get value() { return preview.pages[finalRenderPageIndex.value].svg_file_id } },
    nextTick,
    message: { success() {} },
    t: (key) => key,
  }, ['sameMeasure'])

  await apply()
  assert.equal(layoutPreviewPageIndex.value, 0)
  assert.equal(finalRenderPageIndex.value, 2)
  assert.deepEqual(revealed, [['new-3', anchor]])
  assert.deepEqual(saved.map(([batchId, state]) => [batchId, state.renderPageFileIds]), [
    ['batch-a', ['new-1', 'new-2', 'new-3']],
  ])
  assert.equal(source.value, '1=C\n4/4\n1 2 3 4 |')
})

test('a page name opens immediately when clean and confirms a switch before saving edits', () => {
  let scheduled
  let needsConfirmation = false
  const pendingHistoryPageId = ref(null)
  const opened = []
  const click = convertViewFunction('handleHistoryPageNameClick', {
    HISTORY_NAME_CLICK_DELAY: 500,
    historyNameClickTimer: undefined,
    historyPageNameClick: null,
    setTimeout: (callback) => { scheduled = callback; return 1 },
    clearTimeout: () => { scheduled = undefined },
    pendingHistoryPageId,
    expandedPages: ref([]),
    restoredPages: new Map(),
    store: { currentBatchId: 'current', isBusy: false, currentPage: { id: 'old-page' } },
    isViewingFinal: ref(false),
    finalRenderPageIndex: ref(0),
    restoreSelection: 0,
    needsConfirmedHistoryPageClick: () => needsConfirmation,
    handleRestorePage: (page, preview) => { opened.push([page.id, !!preview]) },
  }, ['cancelHistoryNameClick'])

  click({ detail: 1 }, { id: 10 })
  assert.deepEqual(opened, [[10, true]])

  needsConfirmation = true
  click({ detail: 1 }, { id: 11 })
  assert.deepEqual(opened, [[10, true]])
  assert.equal(pendingHistoryPageId.value, 11)
  click({ detail: 2 }, { id: 11 })
  assert.deepEqual(opened, [[10, true]])
  scheduled()
  assert.deepEqual(opened, [[10, true], [11, false]])
  assert.equal(pendingHistoryPageId.value, null)
})

test('history list renders before its count and ignores an older count response', async () => {
  const counts = [deferred(), deferred()]
  const batches = [{ id: 1 }]
  let countRequest = 0
  const load = createLoader({
    '../stores/log': { useLogStore: () => ({ addError: (error) => assert.fail(error) }) },
    '../api/history': { historyApi: { list: async () => batches, count: () => counts[countRequest++].promise } },
    '../api/client': { requireData: promise => promise },
    '../i18n': { t: (_, { msg }) => msg },
  })
  const { loadHistory, histBatches, histLoading, historyListPending, historyTotal } =
    load('composables/useHistoryList.ts').useHistoryList(() => {})

  const firstLoad = loadHistory()
  await settle()
  assert.deepEqual(histBatches.value, batches)
  assert.equal(histLoading.value, false)
  assert.equal(historyListPending.value, false)
  assert.equal(historyTotal.value, null)

  await loadHistory()
  counts[1].resolve({ data: 21, error: null })
  await settle()
  assert.equal(historyTotal.value, 21)
  counts[0].resolve({ data: 20, error: null })
  await firstLoad
  assert.equal(historyTotal.value, 21)
})

function reorderFixture(text, workspace) {
  const reorder = deferred()
  const requests = []
  const changes = []
  const store = workspace ?? { pages: [], reorderBatchPages: (batch, ids) => changes.push([batch, ids]) }
  function batch(id) {
    return {
      id, jianpu_text: text ?? '// @page 1\n1 |\n// @page 2\n2 |',
      pages: [1, 2].map(n => ({
        id: id * 10 + n, status: 'completed', input_file_name: n + '.png', jianpu_text: n + ' |',
      })),
    }
  }
  const load = createLoader({
    vue: { ref, computed, onUnmounted() {} },
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/log': { useLogStore: () => ({ addError: assert.fail }) },
    '../api/history': { historyApi: { get: async id => batch(id), reorderPages: (_id, body) => {
      requests.push(body)
      return reorder.promise
    } } },
    '../api/client': { requireData: result => result },
    'naive-ui': { useMessage: () => ({ success() {}, error: assert.fail }) },
    '../i18n': { t: key => key },
  })
  const detail = load('composables/useHistoryDetails.ts').useHistoryDetails({ histBatches: ref([]) })
  const drag = load('composables/useHistoryReorder.ts').useHistoryReorder(detail, () => {})

  return { detail, drag, batch, changes, requests, reorder }
}

test('换批次后到达的旧排序回执只更新原工作区，不能替换当前历史详情', async () => {

  const { detail, drag, batch, changes, reorder } = reorderFixture()
  await detail.changeExpandedBatch(4)
  drag.handlePageDragStart({}, 0)
  drag.handlePageDrop(1)
  assert.equal(drag.isReordering.value, true)
  await detail.changeExpandedBatch(7)
  reorder.resolve(batch(4))
  await settle()
  assert.equal(drag.isReordering.value, false)
  assert.deepEqual(changes, [[4, [42, 41]]])
  assert.deepEqual(detail.expandedPages.value.map(page => page.id), [71, 72])
  assert.equal((await detail.fetchStableHistoryBatch(7)).id, 7)
})

test('批次只有页标记时，先补回对应的源页正文再重排一次', async () => {
  const { detail, drag, batch, requests, reorder } = reorderFixture('// @page 1\n// @page 2')
  await detail.changeExpandedBatch(4)
  drag.handlePageDragStart({}, 0)
  drag.handlePageDrop(1)
  reorder.resolve(batch(4))
  await settle()
  assert.deepEqual(requests[0].pages, [
    { page_id: 42, jianpu_text: '2 |' },
    { page_id: 41, jianpu_text: '1 |' },
  ])
  assert.equal(requests[0].jianpu_text, '// @page 1 name="2.png"\n2 |\n// @page 2 name="1.png"\n1 |')
})

test('换序保留曲名、继承速度并允许失败页缺少正文段', async () => {
  const { detail, drag, requests, reorder, batch } = reorderFixture('// @page 1 name="2.png"\ntitle=春\ntempo=66\n2 |')
  await detail.changeExpandedBatch(4)
  detail.expandedPages.value[0].status = 'failed'
  drag.handlePageDragStart({}, 1)
  drag.handlePageDrop(0)
  reorder.resolve(batch(4))
  await settle()
  assert.equal(requests[0].pages[1].jianpu_text, '')
  assert.match(requests[0].pages[0].jianpu_text, /title=春/)
})

test('后页移至开头仍继承前页曲名、调拍和速度', async () => {
  const text = '// @page 1\ntitle=春\ntempo=66\n1=F\n3/4\n1 |\n// @page 2\n2 |'
  const { detail, drag, requests, reorder, batch } = reorderFixture(text)
  await detail.changeExpandedBatch(4)
  drag.handlePageDragStart({}, 1)
  drag.handlePageDrop(0)
  reorder.resolve(batch(4))
  await settle()
  const body = requests[0].pages[0].jianpu_text
  for (const field of ['title=春', 'tempo=66', '1=F', '3/4', '2 |']) assert.ok(body.includes(field))
  assert.equal(requests[0].jianpu_text.match(/title=春/g).length, 1)
})

for (const phase of ['before', 'during']) {
  test('排序保留未保存编辑与选页 ' + phase, async () => {
    const { createRequire } = await import('node:module')
    const { createPinia, setActivePinia } = createRequire(import.meta.url)('pinia')
    setActivePinia(createPinia())
    const store = createLoader({ '../i18n': { t: key => key } })('stores/workspace.ts').useWorkspaceStore()
    const { detail, drag, requests, reorder, batch } = reorderFixture(undefined, store)
    await detail.changeExpandedBatch(4)
    store.loadBatch(batch(4).pages.map(p => ({
      historyBatchId: 4, historyPageId: p.id, inputFileName: p.input_file_name, jianpuText: p.jianpu_text,
    })), 0, ['old'], batch(4).jianpu_text)
    const edit = () => store.setBatchJianpuText(batch(4).jianpu_text.replace('1 |', '7 |'), true)
    if (phase === 'before') edit()
    drag.handlePageDragStart({}, 0)
    drag.handlePageDrop(1)
    if (phase === 'during') edit()
    reorder.resolve(batch(4))
    await settle()
    assert.equal(requests[0].pages[1].jianpu_text, '1 |')
    assert.equal(store.currentBatchJianpuText, '// @page 1\n2 |\n// @page 2\n7 |')
    assert.equal(store.currentBatchJianpuDirty, true)
    assert.equal(store.currentBatchRenderOutputStale, true)
    assert.equal(store.currentPageIndex, 1)
    assert.equal(store.currentPage.historyPageId, 41)
  })
}

test('换序后重开按新正文校准原谱锚点，待同步页保留原始内容', () => {
  const load = createLoader()
  const { orderedSourcePages } = load('utils/historyPageOrder.ts')
  const { restoreSourcePage } = load('utils/historyPageState.ts')
  const anchor = { source_id: 's1:i2', start_utf16: 0, end_utf16: 1, valid: true }
  const body = 'title=春\ntempo=66\n2 |'
  const page = restoreSourcePage({
    id: 42, input_file_name: '2.png', jianpu_text: body, text_anchor_baseline_text: '2 |',
    text_anchor_baseline_anchors: [anchor], text_anchors: [anchor],
  })
  assert.equal(page.textAnchors[0].start_utf16, body.indexOf('2'))
  const pending = { id: 'p1', historyPageId: 41, jianpuText: '1 |' }
  const ordered = orderedSourcePages([pending, page], [42, 41], [{ jianpuText: body }, { jianpuText: '' }], ['p1'])
  assert.equal(ordered[1], pending)
})

test('换序保留跨页连线原始端点，不改写音符或歌词', () => {
  const { planPageOrder } = createLoader()('utils/historyPageOrder.ts')
  const pages = [1, 2, 3].map(id => ({ id, input_file_name: id + '.png', jianpu_text: '' }))
  const text = '// @page 1\n(1 2 3~ |\n// @page 2\n~3 4 5) |\n/L: 春 风 来/\n// @page 3\n6 7 1 |'
  const plan = planPageOrder(pages, text, [2, 0, 1])
  assert.deepEqual(plan.pages.map(x => x.jianpu_text), ['6 7 1 |', '(1 2 3~ |', '~3 4 5) |\n/L: 春 风 来/'])
  assert.equal(planPageOrder(pages, '// @page 1\n1 |\n// @page 1\n2 |', [2, 0, 1]), null)
})

test('排序等待中重新打开同批次后，不覆盖新工作区的编辑', async () => {
  const changes = []
  const store = {
    pages: [{ historyBatchId: 4, historyPageId: 41, batchId: 'old' }, { historyBatchId: 4, historyPageId: 42, batchId: 'old' }],
    batchJianpuTextFor: id => '// @page 1\n' + (id === 'new' ? '7' : '1') + ' |\n// @page 2\n2 |',
    isBatchJianpuDirty: id => id === 'new',
    reorderBatchPages: (...args) => changes.push(args),
  }
  const { detail, drag, reorder, batch } = reorderFixture(undefined, store)
  await detail.changeExpandedBatch(4)
  drag.handlePageDragStart({}, 0)
  drag.handlePageDrop(1)
  store.pages = store.pages.map(page => ({ ...page, batchId: 'new' }))
  reorder.resolve(batch(4))
  await settle()
  assert.equal(changes[0][3], '// @page 1\n2 |\n// @page 2\n7 |')
  assert.equal(changes[0][4], true)
})
