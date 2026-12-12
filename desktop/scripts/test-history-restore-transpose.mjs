import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { compileScript, parse } from 'vue/compiler-sfc'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'

const require = createRequire(import.meta.url)
const { createRenderer, effectScope, h, nextTick, reactive, ref, watch } = require('vue')
const { createPinia, setActivePinia } = require('pinia')
const root = fileURLToPath(new URL('../src/renderer/src/', import.meta.url))
const before = '1=C\n4/4\n1 2 3 4 |'
const edited = '1=D\n4/4\n1 2 3 4 |'
const transposed = "1=D\n4/4\n7, #1 2 3 |"
const success = { data: { transposed_text: transposed }, error: null }

// Compile the real modules and SFC setup; replace only environment/API boundaries.
function createLoader(overrides) {
  const cache = new Map()
  return function load(relative) {
    const filename = path.resolve(root, relative)
    if (overrides[filename]) return overrides[filename]
    if (filename.endsWith('.json')) return { default: require(filename) }
    if (cache.has(filename)) return cache.get(filename)
    const text = fs.readFileSync(filename, 'utf8')
    const source = filename.endsWith('.vue')
      ? compileScript(parse(text, { filename }).descriptor, { id: filename }).content
      : text
    const compiled = ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      fileName: filename,
    }).outputText
    const module = { exports: {} }
    cache.set(filename, module.exports)
    const localRequire = (specifier) => {
      if (overrides[specifier]) return overrides[specifier]
      if (!specifier.startsWith('.')) return require(specifier)
      const resolved = path.resolve(path.dirname(filename), specifier)
      if (path.extname(resolved)) return load(resolved)
      if (fs.existsSync(`${resolved}.ts`)) return load(`${resolved}.ts`)
      return load(path.join(resolved, 'index.ts'))
    }
    new Function('require', 'module', 'exports', compiled)(localRequire, module, module.exports)
    return module.exports
  }
}

const renderer = createRenderer({
  createComment: () => ({}),
  insert() {},
  remove() {},
  parentNode: () => null,
  nextSibling: () => null,
})

function deferred() {
  let resolve
  const promise = new Promise((done) => { resolve = done })
  return { promise, resolve }
}

async function settle() {
  await new Promise((resolve) => setImmediate(resolve))
  await nextTick()
}

function convertViewFunction(name, bindings, dependencies = [], watcherSources = []) {
  const source = parse(fs.readFileSync(path.join(root, 'views/ConvertView.vue'), 'utf8')).descriptor.scriptSetup.content
  const ast = ts.createSourceFile('ConvertView.ts', source, ts.ScriptTarget.Latest, true)
  const load = createLoader({})
  bindings = { ...load('i18n/notice.ts'), present: load('i18n/index.ts').present, ...bindings }
  const names = new Set([name, 'handleMissingMusicxml', ...dependencies])
  const declarations = ast.statements
    .filter((node) => (
      ts.isFunctionDeclaration(node) && names.has(node.name.text)
    ) || (
      ts.isExpressionStatement(node)
      && watcherSources.some((source) => node.getText(ast).startsWith(`watch(${source},`))
    ))
    .map((node) => node.getText(ast)).join('\n')
  assert.equal(declarations.includes(name), true)
  const compiled = ts.transpileModule(declarations, {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText
  return new Function(...Object.keys(bindings), `${compiled}\nreturn ${name};`)(...Object.values(bindings))
}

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
    syntaxStore: { clear() {}, schedule() {} },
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
  const histBatches = ref([])
  const histLoading = ref(false)
  const historyListPending = ref(false)
  const historyTotal = ref(null)
  let countRequest = 0
  const loadHistory = convertViewFunction('loadHistory', {
    historyListRequestSeq: 0, HISTORY_PAGE_SIZE: 20, histBatches, histLoading,
    historyListPending, historyTotal, historyLoadingMore: ref(false), historyHasMore: ref(false),
    expandedBatchId: ref(null), syncExpandedBatchSummary() {},
    log: { addError: (error) => assert.fail(error) }, t: (_, { msg }) => msg,
    historyApi: { list: async () => batches, count: () => counts[countRequest++].promise },
    requireData: (promise) => promise,
  })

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

function setup(t, entrypoint = 'convert', {
  enabled = true, renderGate = null, forceRender = false, pageCount = 1, layoutOverride = null, pageNameClick,
} = {}) {
  const requests = []
  const renderRequests = []
  const saved = []
  const events = []
  const errors = []
  const warnings = []
  const renderLogs = []
  const isViewingFinal = ref(true)
  const previousEngineRender = ref(null)
  const pending = deferred()
  const settings = reactive({
    loaded: true,
    async load() {},
    jianpuAutoTranspose: enabled,
    jianpuLayoutKey: 'layout',
    jianpuLayoutRequest: makeLayoutConfig(),
  })
  const message = { error: (value) => errors.push(value), warning: (value) => warnings.push(value), info() {}, success() {} }
  const log = { addError() {}, addLog: (value, level) => renderLogs.push([value, level]) }
  const historyApi = {
    async saveBatch(id, request) {
      events.push('save')
      saved.push(JSON.parse(JSON.stringify(request)))
      return {
        data: { ...request, id, pages: request.pages.map((page) => ({ ...page, id: page.page_id })) },
        error: null,
      }
    },
    async get() {
      events.push('get')
      const pages = Array.from({ length: pageCount }, (_, index) => ({
        id: 200 + index,
        input_file_name: `target-${index + 1}.png`,
        input_file_id: '',
        jianpu_text: `// @page ${index + 1}\n${before}`,
      }))
      return {
        data: {
          id: 20,
          pages,
          jianpu_text: pages.map((page) => page.jianpu_text).join('\n'),
          render_page_file_ids: Array.from({ length: pageCount }, (_, index) => `rendered-${index}`),
          render_page_ocr_texts: [],
          render_layout_key: load('utils/jianpuLayout.ts').jianpuLayoutConfigKey(layoutOverride ?? settings.jianpuLayoutRequest),
          render_layout_override: layoutOverride,
          render_output_stale: forceRender,
          engine_version: 'publication-57',
          current_engine_version: 'publication-57',
        },
        error: null,
      }
    },
    async updateRenderState(id, request) {
      return { data: { id, ...request }, error: null }
    },
  }
  const mocks = {
    'naive-ui': { useMessage: () => message },
    [path.join(root, 'stores/settings.ts')]: { useSettingsStore: () => settings },
    [path.join(root, 'stores/log.ts')]: { useLogStore: () => log },
    [path.join(root, 'api/jianpu.ts')]: { jianpuApi: { rekeyText: async (request) => {
      requests.push(request)
      return pending.promise
    } } },
    [path.join(root, 'api/history.ts')]: { historyApi },
    [path.join(root, 'api/client.ts')]: {
      ApiError: class ApiError extends Error {},
      requireData: async (promise) => {
        const result = await promise
        if (result.error) throw result.error
        return result.data
      },
    },
    [path.join(root, 'api/files.ts')]: { filesApi: { existsMany: async (ids) => ({ data: Object.fromEntries(ids.map((id) => [id, true])), error: null }) } },
    [path.join(root, 'utils/historyEvents.ts')]: { notifyHistoryUpdated() {} },
    [path.join(root, 'composables/usePublicationRender.ts')]: { usePublicationRender: () => ({
      batchA4: async (request) => {
        renderRequests.push(request)
        return renderGate || ({
        data: {
          pages: Array.from({ length: pageCount }, (_, index) => ({
            page_index: index,
            svg_file_id: `new-render-${index}`,
            layout_key: 'layout',
          })),
          svg_file_id: '',
        },
        error: null,
      })
      }
    }) },
    [path.join(root, 'composables/useViewPersistence.ts')]: { loadEditorScroll: () => null, saveEditorScroll() {} },
  }
  const load = createLoader(mocks)
  setActivePinia(createPinia())
  const store = load('stores/workspace.ts').useWorkspaceStore()
  store.loadBatch([{ inputFileName: 'current.png', inputFileId: '', historyBatchId: 10, historyPageId: 100, jianpuText: before }], 0, [], before)
  const originalBatchId = store.currentBatchId
  const model = ref(before)
  const stopWatch = watch(model, (text) => store.setBatchJianpuText(text, true))
  const Editor = load('components/JianpuEditor.vue').default
  Editor.render = () => null
  const editorRef = ref(null)
  const app = renderer.createApp({ render: () => h(Editor, {
    ref: editorRef,
    modelValue: model.value,
    'onUpdate:modelValue': (text) => { model.value = text },
  }) })
  app.mount({})
  const editor = editorRef.value
  t.after(() => { stopWatch(); app.unmount() })
  const flushPendingEdits = async (mode) => {
    events.push('flush')
    await editor.flushPendingAutoTranspose(mode)
  }
  let restore
  if (entrypoint === 'convert') {
    const persist = convertViewFunction('persistUnsavedBeforeReplace', {
      store, log, message, jianpuEditorRef: { value: { flushPendingAutoTranspose: flushPendingEdits } },
      jianpuInlineEditorRef: { value: null }, svgPreviewRef: { value: null },
      workspacePersistence: load('utils/workspacePersistence.ts').createWorkspacePersistence(historyApi),
      isRenderAborted: () => false,
      t: load('i18n/index.ts').t,
    }, ['flushPendingEdits', 'actionLabel'])
    restore = () => persist('restore')
  } else {
    const { isRenderLayoutStale, jianpuLayoutConfigKey } = load('utils/jianpuLayout.ts')
    const renderFinalBatch = async () => {
      renderRequests.push('render')
      if (renderGate) throw (await renderGate).error
      const ids = ['new-render-0']
      store.setBatchRenderPageFileIds(ids)
      return ids
    }
    const restorePage = convertViewFunction('handleRestorePage', {
      store, log, message, settings, nextTick, watch, renderFinalBatch, isRenderLayoutStale,
      expandedBatchId: ref(20), expandedPages: ref([]), isViewingFinal,
      expandedBatchDetail: null, restoreSelection: 0, restoredPages: new Map(),
      finalRenderPageIndex: ref(0),
      currentLayoutKey: { get value() { return jianpuLayoutConfigKey(settings.jianpuLayoutRequest) } },
      persistUnsavedBeforeReplace: async () => true,
      fetchStableHistoryBatch: async () => (await historyApi.get()).data,
      filesApi: mocks[path.join(root, 'api/files.ts')].filesApi,
      ...mocks[path.join(root, 'api/client.ts')],
      historyApi,
      isRenderAborted: () => false, handleJianpuOutputBlocked: () => false,
      needsConfirmedHistoryPageClick: () => false,
      historyPageNameClick: pageNameClick ?? null,
      flashCurrentPageSection() {},
      previousEngineRender,
      activateRenderView: () => { isViewingFinal.value = true },
      ...load('utils/ocrText.ts'),
      ...load('utils/historyPageState.ts'),
      ...load('utils/liveRecognitionState.ts'),
      ...load('i18n/index.ts'),
    })
    restore = () => restorePage({ id: 200 }, pageNameClick)
  }
  return {
    store, model, editor, settings, requests, renderRequests, saved, events, errors, warnings, renderLogs,
    isViewingFinal, previousEngineRender,
    pending, originalBatchId,
    historyApi, rekeyApi: mocks[path.join(root, 'api/jianpu.ts')].jianpuApi, restore,
    async edit(text = edited) {
      const old = model.value
      model.value = text
      editor.$.setupState.scheduleKeyChangeCheck(old, text)
      await nextTick()
    },
  }
}

test('pasting the first score keeps its written key and allows saving', async (t) => {
  const ctx = setup(t)
  ctx.model.value = edited
  ctx.editor.$.setupState.scheduleKeyChangeCheck('title=Draft\n', edited)
  await nextTick()
  await ctx.editor.flushPendingAutoTranspose('save')
  assert.equal(ctx.model.value, edited)
  assert.deepEqual(ctx.requests, [])
})

test('preview keeps the current text after an ambiguous key edit and saving checks it again', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const preview = ctx.editor.flushPendingAutoTranspose('preview')
  ctx.pending.resolve({ data: { skip_reason: 'unresolvable_key_change' }, error: null })
  await preview

  assert.equal(ctx.model.value, edited)
  assert.equal(ctx.requests.length, 1)
  assert.deepEqual(ctx.warnings, [])
  await assert.rejects(ctx.editor.flushPendingAutoTranspose())
  assert.equal(ctx.requests.length, 2)
  assert.equal(ctx.model.value, edited)
})

test('preview can keep invalid source after the automatic transpose parser skips it', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const preview = ctx.editor.flushPendingAutoTranspose('preview')
  ctx.pending.resolve({ data: { skip_reason: 'parse_error' }, error: null })
  await preview
  assert.equal(ctx.model.value, edited)
  assert.equal(ctx.requests.length, 1)
  assert.deepEqual(ctx.warnings, [])
})

test('Backspace removes the trailing newline after the final Jianpu barline', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertLineBreak', target: { value: `${before}\n`, selectionStart: before.length + 1 } })
  await nextTick()
  assert.equal(model.value, `${before}\n`)

  onInput({ inputType: 'deleteContentBackward', target: { value: before, selectionStart: before.length } })
  await nextTick()
  assert.equal(model.value, before)
})

test('typing a Jianpu barline still inserts a newline and typing a repeat marker removes it', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  model.value = before.slice(0, -1)
  await nextTick()
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertText', data: '|', target: { value: before, selectionStart: before.length } })
  await nextTick()
  assert.equal(model.value, `${before}\n`)

  onInput({ inputType: 'insertText', data: ':', target: { value: `${before}:\n`, selectionStart: before.length + 1 } })
  await nextTick()
  assert.equal(model.value, `${before}:`)
})

test('typing a multi-measure rest attaches the asterisk to its barline', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  const rest = '1=C\n4/4\nw0 |'
  model.value = rest.slice(0, -1)
  await nextTick()
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertText', data: '|', target: { value: rest, selectionStart: rest.length } })
  await nextTick()
  assert.equal(model.value, rest + '\n')

  onInput({ inputType: 'insertText', data: '*', target: { value: rest + '\n*', selectionStart: rest.length + 2 } })
  await nextTick()
  assert.equal(model.value, rest + '*')
  onInput({ inputType: 'insertText', data: '8', target: { value: rest + '*8', selectionStart: rest.length + 2 } })
  await nextTick()
  assert.equal(model.value, rest + '*8')
})

test(`convert: restore saves transposed notes when called during debounce`, async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved.length, 0, 'must not save before the transpose response')
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
  assert.deepEqual(ctx.requests[0], { text: edited, previous_text: before })
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: restore waits for an in-flight transpose without a second request`, async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t, 'convert')
  await ctx.edit()
  t.mock.timers.tick(600)
  assert.equal(ctx.requests.length, 1)
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.saved.length, 0)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

test(`convert: flush runs before the dirty check`, async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  ctx.store.acknowledgeBatchChanges(ctx.store.captureBatchChangeRevision(ctx.originalBatchId), undefined, ctx.originalBatchId)
  assert.equal(ctx.store.hasUnsavedChanges, false)
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

for (const result of [
  { data: null, error: new Error('offline') },
  { data: { transposed_text: '' }, error: null },
]) {
  test(`convert: failed or skipped transpose cancels restore (${result.error?.message ?? result.data.skip_reason ?? 'empty result'})`, async (t) => {
    const ctx = setup(t, 'convert')
    await ctx.edit()
    const restoring = ctx.restore()
    ctx.pending.resolve(result)
    assert.equal(await restoring, false)
    assert.equal(ctx.saved.length, 0)
    assert.equal(ctx.events.includes('get'), false)
    assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
    assert.equal(ctx.store.currentBatchJianpuText, edited)
    assert.equal(ctx.store.hasUnsavedChanges, true)
    assert.equal(ctx.store.isBusy, false)
    assert.equal(ctx.errors.length, 1)
    assert.equal(await ctx.restore(), false, 'a second restore must not silently save the failed edit')
    assert.equal(ctx.saved.length, 0)
  })
}

test('convert: a syntax error during automatic transposition still permits source persistence', async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve({ data: { skip_reason: 'parse_error' }, error: null })
  assert.equal(await restoring, true)
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved[0].jianpu_text, edited)
  assert.equal(ctx.store.hasUnsavedChanges, false)
})

test(`convert: a save failure keeps the transposed current batch`, async (t) => {
  const ctx = setup(t, 'convert')
  ctx.historyApi.saveBatch = async () => ({ data: null, error: new Error('save failed') })
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve(success)
  assert.equal(await restoring, false)
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
  assert.equal(ctx.store.currentBatchJianpuText, transposed)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: restore without pending edits does not transpose or save`, async (t) => {
  const ctx = setup(t, 'convert')
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.requests.length, 0)
  assert.equal(ctx.saved.length, 0)
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: disabled auto-transpose preserves explicitly edited notes`, async (t) => {
  const ctx = setup(t, 'convert', { enabled: false })
  await ctx.edit()
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.requests.length, 0)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

for (const emptyState of ['no selected batch', 'removed final page']) {
  test(`convert: ${emptyState} edits do not block history replacement`, async (t) => {
    const ctx = setup(t, 'convert', { enabled: false })
    if (emptyState === 'no selected batch') ctx.store.reset()
    else ctx.store.removePage(0)
    await ctx.edit('1 2 3 |')

    assert.equal(ctx.store.currentBatchId, null)
    assert.equal(ctx.store.hasUnsavedChanges, true)
    assert.equal(await ctx.restore(), true)
    assert.equal(ctx.saved.length, 0)
    assert.equal(ctx.errors.length, 0)
  })
}

for (const deletion of ['single deletion', 'delete-all']) {
  test(`convert: ${deletion} of the source batch does not block replacement`, async (t) => {
    const ctx = setup(t, 'convert', { enabled: false })
    ctx.historyApi.saveBatch = async () => ({
      data: null,
      error: Object.assign(new Error('Batch not found'), { status: 404 }),
    })
    await ctx.edit()

    assert.equal(await ctx.restore(), true)
    assert.equal(ctx.store.isBusy, false)
    assert.equal(ctx.errors.length, 0)
  })
}

test('a stale transpose response cannot authorize history replacement', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  ctx.model.value = '1=G\n4/4\n1 2 3 4 |'
  await nextTick()
  ctx.pending.resolve(success)
  assert.equal(await restoring, false)
  assert.equal(ctx.saved.length, 0)
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
})

test('a successful unchanged transpose is safe to save', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve({ data: { transposed_text: edited }, error: null })
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

test('a rejected background request is handled and a restore can retry its original baseline', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t)
  ctx.rekeyApi.rekeyText = async () => { throw new Error('offline') }
  await ctx.edit()
  t.mock.timers.tick(600)
  await settle()
  assert.equal(ctx.editor.transposing, false)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  ctx.rekeyApi.rekeyText = async (request) => {
    ctx.requests.push(request)
    return success
  }
  assert.equal(await ctx.restore(), true)
  assert.deepEqual(ctx.requests, [{ text: edited, previous_text: before }])
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

test('disabling auto-transpose invalidates an in-flight result without blocking later manual saves', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t)
  await ctx.edit()
  t.mock.timers.tick(600)
  ctx.settings.jianpuAutoTranspose = false
  await nextTick()
  ctx.pending.resolve(success)
  await settle()
  assert.equal(ctx.model.value, edited)
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

test('reopening a running history batch keeps the recognition task attached to its page', (t) => {
  const { store } = setup(t)
  const pages = [
    { inputFileName: 'first.png', historyBatchId: 20, historyPageId: 200, status: 'completed' },
    { inputFileName: 'second.png', historyBatchId: 20, historyPageId: 201, status: 'processing', taskId: 'omr-2' },
  ]
  store.loadBatch(pages, 0)
  const recognitionBatchId = store.currentBatchId
  const recognitionPageId = store.currentBatchPages[1].id

  store.loadBatch(pages, 1)

  assert.equal(store.currentBatchId, recognitionBatchId)
  assert.equal(store.currentPage.id, recognitionPageId)
  assert.equal(store.currentPage.taskId, 'omr-2')
  assert.equal(store.patchPageById(recognitionPageId, { status: 'completed' }), true)
  assert.equal(store.currentPage.status, 'completed')

  store.loadBatch([{ ...pages[0], historyBatchId: 30, historyPageId: 300 }], 0)
  assert.notEqual(store.currentBatchId, recognitionBatchId)
})

test('switching history batches retains the whole batch until its recognition result is saved', () => {
  const load = createLoader({ 'naive-ui': { enUS: {}, zhCN: {}, dateEnUS: {}, dateZhCN: {} } })
  setActivePinia(createPinia())
  const store = load('stores/workspace.ts').useWorkspaceStore()
  const { registerLiveRecognitionPage, clearLiveRecognitionPage } = load('utils/liveRecognitionState.ts')
  const running = [
    { inputFileName: 'first.png', historyBatchId: 20, historyPageId: 200, status: 'completed' },
    { inputFileName: 'second.png', historyBatchId: 20, historyPageId: 201, status: 'processing', taskId: 'omr-2' },
  ]
  const other = [{ inputFileName: 'other.png', historyBatchId: 30, historyPageId: 300 }]
  store.loadBatch(running, 0, [], before)
  const originalBatchId = store.currentBatchId
  const recognitionPageId = store.currentBatchPages[1].id
  const originalText = store.currentBatchJianpuText
  registerLiveRecognitionPage(recognitionPageId, 201)

  store.loadBatch(other, 0, [], edited)
  assert.deepEqual(store.currentBatchPages.map((page) => page.historyPageId), [300])
  assert.deepEqual(store.pages.filter((page) => page.batchId === originalBatchId)
    .map((page) => page.historyPageId), [200, 201])
  assert.equal(store.batchJianpuTextFor(originalBatchId), originalText)

  store.loadBatch(running, 1, [], before)
  assert.equal(store.currentBatchId, originalBatchId)
  assert.equal(store.currentPage.id, recognitionPageId)
  assert.equal(store.pages.filter((page) => page.historyPageId === 201).length, 1)

  store.loadBatch(other, 0, [], edited)
  const viewingPage = store.currentPage
  const viewingText = store.currentBatchJianpuText
  store.patchPageById(recognitionPageId, { status: 'completed', taskId: '' })
  store.setBatchJianpuText(transposed, false, originalBatchId)
  clearLiveRecognitionPage(recognitionPageId)
  assert.equal(store.currentPage, viewingPage)
  assert.equal(store.currentBatchJianpuText, viewingText)

  store.loadBatch(other, 0, [], edited)
  assert.deepEqual(store.pages.map((page) => page.historyPageId), [300])
  assert.equal(store.batchJianpuTextFor(originalBatchId), '')
})

test('restoring a previous engine version opens source and retains the stale cache for render mode', async (t) => {
  const ctx = setup(t, 'convert-history', { enabled: false })
  const get = ctx.historyApi.get
  ctx.historyApi.get = async () => {
    const result = await get()
    result.data.engine_version = 'publication-37'
    return result
  }

  await ctx.restore()
  await settle()
  assert.deepEqual(ctx.store.currentBatchRenderPageFileIds, ['rendered-0'])
  assert.equal(ctx.store.currentBatchRenderOutputStale, true)
  assert.equal(ctx.isViewingFinal.value, false)
  assert.deepEqual(ctx.previousEngineRender.value, {
    batchId: ctx.store.currentBatchId, text: ctx.store.currentBatchJianpuText,
  })
})

test('a provisional history page stays in source after the click is confirmed', async (t) => {
  const pageNameClick = { openedBatchId: null, retainedBatchIds: [], finishRestore: null }
  const ctx = setup(t, 'convert-history', { enabled: false, forceRender: true, pageNameClick })
  await ctx.restore()
  await settle()

  assert.equal(pageNameClick.openedBatchId, ctx.store.currentBatchId)
  assert.deepEqual(pageNameClick.retainedBatchIds, [ctx.originalBatchId])
  assert.equal(ctx.isViewingFinal.value, false)
  pageNameClick.finishRestore()
  assert.equal(ctx.isViewingFinal.value, false)
})

test(`convert-history: edits during pending history detail are not replaced`, async (t) => {
  const ctx = setup(t, 'convert-history', { enabled: false })
  const started = deferred()
  const ready = deferred()
  const get = ctx.historyApi.get
  ctx.historyApi.get = async () => {
    started.resolve()
    await ready.promise
    return get()
  }

  const restoring = ctx.restore()
  await started.promise
  ctx.store.setBatchJianpuText(edited, true)
  ready.resolve()
  await restoring

  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
  assert.equal(ctx.store.currentBatchJianpuText, edited)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  assert.equal(ctx.renderRequests.length, 0)
})

test(`convert-history: workspace restores before settings finish, then reuses the matching render`, async (t) => {
  const ctx = setup(t, 'convert-history', { enabled: false })
  const settingsReady = deferred()
  const layout = makeLayoutConfig({ jianpu_content_scale_percent: 77 })
  const { jianpuLayoutConfigKey } = createLoader({})('utils/jianpuLayout.ts')
  const get = ctx.historyApi.get
  ctx.historyApi.get = async () => {
    const result = await get()
    result.data.render_layout_key = jianpuLayoutConfigKey(layout)
    return result
  }
  ctx.settings.loaded = false
  ctx.settings.load = async () => {
    await settingsReady.promise
    ctx.settings.jianpuLayoutRequest = layout
    ctx.settings.loaded = true
  }

  const restoring = ctx.restore()
  await settle()
  assert.notEqual(ctx.store.currentBatchId, ctx.originalBatchId)
  assert.equal(ctx.store.currentPage.historyBatchId, 20)
  assert.equal(ctx.renderRequests.length, 0)
  assert.equal(ctx.isViewingFinal.value, false)
  settingsReady.resolve()
  await restoring
  await settle()
  assert.deepEqual(ctx.store.currentBatchRenderPageFileIds, ['rendered-0'])
  assert.equal(ctx.renderRequests.length, 0)
})

test('convert-history: stale history opens source without rebuilding the cached render', async (t) => {
  const ctx = setup(t, 'convert-history', {
    enabled: false,
    forceRender: true,
  })

  await ctx.restore()
  await settle()
  assert.equal(ctx.store.currentPage.historyBatchId, 20)
  assert.deepEqual(ctx.store.currentBatchRenderPageFileIds, ['rendered-0'])
  assert.equal(ctx.store.currentBatchRenderOutputStale, true)
  assert.equal(ctx.isViewingFinal.value, false)
  assert.deepEqual(ctx.errors, [])
  assert.deepEqual(ctx.warnings, [])
})

test('history restores the complete batch override without rendering', async (t) => {
  const override = makeLayoutConfig({
    jianpu_content_scale_percent: 73,
    jianpu_title_size_percent: 140,
    jianpu_measures_per_system: 8,
  })
  const ctx = setup(t, 'convert-history', {
    enabled: false,
    forceRender: true,
    layoutOverride: override,
  })

  await ctx.restore()
  await settle()
  await settle()

  assert.equal(ctx.renderRequests.length, 0)
  assert.deepEqual(ctx.store.currentBatchLayoutOverride, override)
  assert.notEqual(ctx.store.currentBatchLayoutOverride, override)
})

test('opening the render view rebuilds missing pages, including a later cache loss', async (t) => {
  const { computed, effectScope } = require('vue')
  const load = createLoader({ 'naive-ui': { useMessage: () => {}, enUS: {}, zhCN: {}, dateEnUS: {}, dateZhCN: {} } })
  setActivePinia(createPinia())
  const store = load('stores/workspace.ts').useWorkspaceStore()
  store.loadBatch([{
    inputFileName: 'score.png', inputFileId: '', musicxmlFileId: 'xml',
    originalMusicxml: '<score-partwise/>', jianpuText: edited,
    historyBatchId: 10, historyPageId: 100,
  }], 0, ['old-render'], edited)
  const isViewingFinal = ref(true)
  const finalSvgFileIds = ref(['old-render'])
  const finalRenderPageIndex = ref(0)
  const errors = []
  const renderRequests = []
  const savedRenders = []
  const missingRenderIds = ref(new Set())
  const layout = load('utils/jianpuLayout.ts')
  const { parseJianpuPageSections } = load('utils/jianpuPageSections.ts')
  const layoutConfig = ref(makeLayoutConfig())
  const layoutKey = layout.jianpuLayoutConfigKey(layoutConfig.value)
  const workspacePersistence = load('utils/workspacePersistence.ts').createWorkspacePersistence({
    async saveBatch(id, request) {
      return { data: { ...request, id, pages: request.pages.map((page) => ({ ...page, id: page.page_id })) } }
    },
    async updateRenderState(id, request) {
      savedRenders.push(request.expected_render_state_revision)
      return { data: { id, ...request } }
    },
  })
  const bindings = {
    store, isViewingFinal, finalSvgFileIds, finalRenderPageIndex, watch,
    measureIndexUnavailable: ref(false), missingRenderIds, previousEngineRender: ref(null),
    requiresFinalRender: computed(() => !store.currentBatchRenderPageFileIds.length || missingRenderIds.value.size > 0),
    clearMeasureJournal() {},
    activeMeasureJournal: ref(null),
    lastPreviewRenderRevision: null, layoutEditorOpen: ref(false), svgPreviewRef: ref(null),
    isRenderingFinal: ref(false), errorLine: ref(-1),
    editMode: ref(false), deletedEntityIds: ref(new Set()), candidateSelections: ref({}),
    jianpuText: ref(edited), currentBatchLocalIndex: ref(0),
    settings: { targetKey: 'C' },
    historyApi: {
      get: async () => {
        const body = parseJianpuPageSections(store.currentBatchJianpuText)[0].body
        return { data: {
          jianpu_text: body,
          pages: [{ id: 100, input_file_name: 'score.png', jianpu_text: body, musicxml_file_id: 'xml', text_hash: store.currentPage.textHash }],
          render_state_revision: 'revision',
        } }
      },
    },
    extractErrorLine: () => -1,
    confirmDiscardUnsaved: async () => true,
    ensureCurrentMusicXml: async () => {},
    convertApi: { musicxmlToJianpu: async () => ({ data: { jianpu_text: before } }) },
    syntaxApi: { validate: async () => assert.fail('preview must not run publication preflight') },
    requireData: async (result) => (await result).data,
    isRenderAborted: () => false,
    handleJianpuOutputBlocked: () => false,
    workspacePersistence,
    ApiError: class ApiError extends Error {},
    message: { error: (value) => errors.push(value), success() {} },
    log: { addLog() {}, addError() {} },
    t: load('i18n/index.ts').t,
    ...load('utils/ocrText.ts'),
    ...load('utils/jianpuPageSections.ts'),
    ...load('utils/musicXmlBatch.ts'),
    ...load('utils/textAnchorTracking.ts'),
    ...load('utils/jianpuTextState.ts'),
    currentLayoutKey: ref(layoutKey),
    isRenderLayoutStale: layout.isRenderLayoutStale,
    loadRenderPageIndex: () => null,
    currentLayoutConfig: layoutConfig,
    buildCurrentBatchRenderRequest: () => ({ pages: [{ jianpu_text: store.currentBatchJianpuText }] }),
    publicationRender: {
      async batchA4(request) {
        assert.equal(request.strict_syntax, false)
        renderRequests.push(request.pages[0].jianpu_text)
        return { data: { pages: [{ svg_file_id: 'new-render', layout_key: layoutKey }] } }
      },
    },
    renderSourcePageLookup: ref({}),
    flushPendingEdits: async () => true,
    ...load('utils/batchRender.ts'),
  }
  const setFinalSvgFileIds = convertViewFunction('setFinalSvgFileIds', bindings)
  const reset = convertViewFunction('resetAll', { ...bindings, setFinalSvgFileIds })
  const scope = effectScope()
  t.after(() => scope.stop())
  const toggle = scope.run(() => convertViewFunction(
    'showRenderView', { ...bindings, setFinalSvgFileIds, canRenderCurrentScore: ref(true) },
    ['activateRenderView', 'automaticRenderRevision', 'generateFinalPreview', 'renderFinalBatch', 'renderInputRevision', 'applyFinalBatch', 'currentPageSvgIds', 'syncCurrentPageSvgPreview'],
    ['automaticRenderRevision', '() => store.svgFileIds', '() => store.currentBatchRenderPageFileIds'],
  ))

  await reset()
  assert.deepEqual(errors, [])
  assert.match(store.currentBatchJianpuText, /^1=C/m)
  assert.equal(isViewingFinal.value, false)
  assert.deepEqual(finalSvgFileIds.value, [])

  await toggle()
  await settle()
  assert.deepEqual(renderRequests, [store.currentBatchJianpuText])
  assert.deepEqual(savedRenders, ['revision'])
  assert.deepEqual(store.currentBatchRenderPageFileIds, ['new-render'])
  assert.equal(isViewingFinal.value, true)
  assert.equal(finalSvgFileIds.value[finalRenderPageIndex.value], 'new-render')
  await toggle()
  await settle()
  assert.equal(renderRequests.length, 1)

  isViewingFinal.value = false
  await settle()
  await toggle()
  missingRenderIds.value = new Set(['new-render'])
  await settle()
  assert.deepEqual(renderRequests, [store.currentBatchJianpuText, store.currentBatchJianpuText])
})

test('export uses the clicked format once while the pending edit is being committed', async () => {
  const pending = deferred()
  const exportFormat = ref('pdf')
  const saved = []
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const run = convertViewFunction('exportScore', {
    store, exportFormat, isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: () => pending.promise,
    renderExportSvgIds: async () => ['page'],
    finalRenderPageIndex: ref(0),
    getExportFilename: ext => 'score.' + ext,
    exportApi: {
      exportRenderedPdf: async () => ({ file_id: 'pdf' }),
      exportRenderedImages: async () => ({ files: [{ file_id: 'png', filename: 'score.png' }] }),
    },
    requireData: result => result,
    finalizeExport: async ({ fileId }, name) => saved.push([fileId, name]),
    log: { addLog() {} }, message: { success() {} }, t: key => key,
  })
  const first = run()
  const second = run()
  exportFormat.value = 'png'
  pending.resolve(true)
  await Promise.all([first, second])
  assert.deepEqual(saved, [['pdf', 'score.pdf']])
  assert.equal(store.isBusy, false)
})

test('a failed edit flush reports the export error and releases the busy state', async () => {
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const errors = []
  const run = convertViewFunction('exportScore', {
    store, exportFormat: ref('pdf'), isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: async () => { throw new Error('transpose failed') },
    isRenderAborted: () => false, handleJianpuOutputBlocked: () => false, extractErrorLine: () => -1,
    log: { addError: entry => errors.push(entry.key) }, message: { error() {} },
  })
  await run()
  assert.deepEqual(errors, ['convert.message.exportFailed'])
  assert.equal(store.isBusy, false)
})

test('export stops if the active batch changes while committing an edit', async () => {
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const run = convertViewFunction('exportScore', {
    store, exportFormat: ref('pdf'), isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: async () => {
      store.currentBatchId = 'b'
      return true
    },
    renderExportSvgIds: () => assert.fail('must not export a different batch'),
  })
  await run()
  assert.equal(store.isBusy, false)
})

test('rendered export checks syntax before reusing a cached preview', async () => {
  const pages = ['cached-preview']
  let diagnostics = [{ severity: 'error', message: 'Invalid note' }]
  const prepareExport = convertViewFunction('renderExportSvgIds', {
    renderInputRevision: () => 'current',
    jianpuText: ref('1 2 INVALID |'),
    syntaxApi: { validate: async (request) => {
      assert.equal(request.purpose, 'publication')
      return { data: { diagnostics } }
    } },
    requireData: async (result) => (await result).data,
    ApiError: class ApiError extends Error {},
    hasFreshRenderCache: () => true,
    store: { currentBatchRenderPageFileIds: pages },
    filesApi: { existsMany: async () => ({ data: { 'cached-preview': true } }) },
    setFinalSvgFileIds: () => {},
    finalSvgFileIds: ref(pages),
    renderFinalBatch: () => assert.fail('valid cached pages should be reused'),
  })
  await assert.rejects(prepareExport(), /Invalid note/)
  diagnostics = []
  assert.deepEqual(await prepareExport(), pages)
})

test('automatic render retains accepted measure edits and repairs missing pages once per revision', async (t) => {
  const { effectScope } = require('vue')
  const scope = effectScope()
  t.after(() => scope.stop())
  const isViewingFinal = ref(false)
  const settings = reactive({ loading: true })
  const editing = ref(true)
  const activeMeasureJournal = ref(null)
  const missingRenderIds = ref(new Set())
  const requiresFinalRender = ref(true)
  const revision = ref('original')
  const store = reactive({ isBusy: false, setBusy(value) { this.isBusy = value } })
  const requests = []
  const errors = []
  const firstRender = deferred()
  scope.run(() => convertViewFunction('automaticRenderRevision', {
    watch, store, settings, isViewingFinal, requiresFinalRender, activeMeasureJournal, missingRenderIds,
    layoutEditorOpen: ref(false), isRenderingFinal: ref(false), canRenderCurrentScore: ref(true),
    svgPreviewRef: ref({ isMeasureEditorOpen: () => editing.value }),
    lastPreviewRenderRevision: null, renderInputRevision: () => revision.value,
    renderFinalBatch: async () => {
      requests.push(revision.value)
      if (requests.length === 1) throw await firstRender.promise
    },
    isRenderAborted: () => false, handleJianpuOutputBlocked: () => false,
    message: { error: (error) => errors.push(error) },
  }, ['generateFinalPreview'], ['automaticRenderRevision']))

  isViewingFinal.value = true
  await settle()
  settings.loading = false
  await settle()
  assert.deepEqual(requests, [])

  activeMeasureJournal.value = { changes: [{ original: '1', text: '2' }] }
  editing.value = false
  await settle()
  assert.deepEqual(requests, [])

  missingRenderIds.value = new Set(['missing-page'])
  await settle()
  assert.deepEqual(requests, ['original'])
  firstRender.resolve(new Error('Render failed'))
  await settle()
  assert.deepEqual(errors, ['Render failed'])
  assert.deepEqual(requests, ['original'])

  revision.value = 'edited'
  await settle()
  assert.deepEqual(requests, ['original', 'edited'])
  assert.equal(store.isBusy, false)
})


// Exercise snapshot navigation with the real restore/confirmation functions and
// editor watchers, so an external editor sync cannot silently re-dirty the store.
function setupSnapshotNavigation(t) {
  const { computed, effectScope } = require('vue')
  const load = createLoader({ 'naive-ui': { useMessage: () => {}, enUS: {}, zhCN: {}, dateEnUS: {}, dateZhCN: {} } })
  setActivePinia(createPinia())
  const store = load('stores/workspace.ts').useWorkspaceStore()
  store.loadBatch([{
    inputFileName: 'score.png', inputFileId: '', historyBatchId: 10,
    historyPageId: 100, jianpuText: before,
  }], 0, ['rendered-A'], before)
  const jianpuText = ref(before)
  const discardConfirmVisible = ref(false)
  const finalSvgFileIds = ref(['rendered-A'])
  const requests = []
  const bindings = {
    store, jianpuText, discardConfirmVisible, ref, watch, notice: load('i18n/notice.ts').notice,
    discardConfirmAction: ref('恢复历史版本'),
    isViewingFinal: ref(true), snapshotHistoryOpen: ref(true),
    pendingRekeyApplied: ref(null), errorLine: ref(-1),
    syntaxStore: { schedule() {} },
    updateTextAnchorsAfterEdit() {}, updateTextAnchorsAfterRekey() {},
    ...load('utils/musicXmlBatch.ts'),
    setFinalSvgFileIds: (ids) => { finalSvgFileIds.value = ids },
    ...load('utils/jianpuPageSections.ts'),
    ...load('utils/textAnchorTracking.ts'),
    log: { addLog() {} }, message: { success() {} },
    historyApi: { saveBatch: (...args) => requests.push(args) },
    workspacePersistence: { saveBatch: (...args) => requests.push(args) },
    t: load('i18n/index.ts').t,
  }
  const source = parse(fs.readFileSync(path.join(root, 'views/ConvertView.vue'), 'utf8')).descriptor.scriptSetup.content
  const ast = ts.createSourceFile('ConvertView.ts', source, ts.ScriptTarget.Latest, true)
  const names = new Set([
    'restoreJianpuSnapshot', 'confirmDiscardUnsaved', 'settleDiscardConfirmation',
    'snapshotSourceLabel', 'snapshotSourceKey', 'formatSnapshotTime',
  ])
  const declarations = ast.statements.filter((node) => (
    ts.isFunctionDeclaration(node) && names.has(node.name.text)
  ) || (
    ts.isExpressionStatement(node)
    && (node.getText(ast).startsWith('watch(() => store.currentBatchJianpuText,')
      || node.getText(ast).startsWith('watch(jianpuText,'))
  )).map((node) => node.getText(ast)).join('\n')
  const compiled = ts.transpileModule(declarations, {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText
  const scope = effectScope()
  t.after(() => scope.stop())
  const actions = scope.run(() => new Function(...Object.keys(bindings), `
    let discardConfirmResolver = null;
    let editorSyncGeneration = 0;
    let pendingExternalEditorSync = null;
    let inlineMeasureEditText = null;
    const measureJournal = { value: null };
    function clearMeasureJournal() {}
    ${compiled}
    return { restoreJianpuSnapshot, settleDiscardConfirmation };
  `)(...Object.values(bindings)))
  return {
    store, jianpuText, discardConfirmVisible, finalSvgFileIds, requests,
    settle: actions.settleDiscardConfirmation,
    restore: (text) => actions.restoreJianpuSnapshot({
      jianpu_text: text, source: 'save', created_at: '2026-09-01 12:00:00',
    }),
  }
}

test('snapshots: A to B to A stays clean without confirmation or saves', async (t) => {
  const ctx = setupSnapshotNavigation(t)
  for (const text of [edited, before]) {
    await ctx.restore(text)
    await nextTick()
    assert.equal(ctx.jianpuText.value, text)
    assert.equal(ctx.store.currentBatchPages[0].jianpuText, text)
    assert.equal(ctx.store.currentBatchHasUnsavedChanges, false)
    assert.equal(ctx.store.currentBatchJianpuDirty, false)
    assert.equal(ctx.store.hasUnsavedChanges, false)
    assert.equal(ctx.discardConfirmVisible.value, false)
    assert.deepEqual(ctx.store.currentBatchRenderPageFileIds, [])
    assert.deepEqual(ctx.finalSvgFileIds.value, [])
  }
  assert.deepEqual(ctx.requests, [])
})

test('snapshots: real edits prompt; cancel retains them and discard restores cleanly', async (t) => {
  const ctx = setupSnapshotNavigation(t)
  await ctx.restore(edited)
  await nextTick()
  ctx.jianpuText.value = transposed
  await nextTick()
  assert.equal(ctx.store.currentBatchHasUnsavedChanges, true)

  const cancelled = ctx.restore(before)
  assert.equal(ctx.discardConfirmVisible.value, true)
  ctx.settle(false)
  await cancelled
  assert.equal(ctx.store.currentBatchJianpuText, transposed)
  assert.equal(ctx.store.currentBatchHasUnsavedChanges, true)

  const accepted = ctx.restore(before)
  assert.equal(ctx.discardConfirmVisible.value, true)
  ctx.settle(true)
  await accepted
  await nextTick()
  assert.equal(ctx.jianpuText.value, before)
  assert.equal(ctx.store.currentBatchHasUnsavedChanges, false)
  assert.equal(ctx.store.currentBatchPages[0].jianpuDirty, false)
  assert.deepEqual(ctx.requests, [])
})

test('snapshots: restoring only clears jianpu changes, preserving OCR and attachments', async (t) => {
  const ctx = setupSnapshotNavigation(t)
  ctx.store.setBatchJianpuText(transposed, true)
  ctx.store.setBatchRenderPageOcrText(0, 'edited OCR')
  ctx.store.markBatchAttachmentUserEdited()
  const restoring = ctx.restore(edited)
  ctx.settle(true)
  await restoring
  await nextTick()
  const id = ctx.store.currentBatchId
  assert.equal(ctx.store.isBatchChangeKindUnsaved(id, 'jianpu'), false)
  assert.equal(ctx.store.isBatchChangeKindUnsaved(id, 'ocr'), true)
  assert.equal(ctx.store.isBatchChangeKindUnsaved(id, 'attachments'), true)
  assert.equal(ctx.store.hasUnsavedChanges, true)
})

test('snapshots: navigation leaves another batch dirty', async (t) => {
  const ctx = setupSnapshotNavigation(t)
  const originalId = ctx.store.currentBatchId
  ctx.store.addInputPage('other.png', '')
  const otherId = ctx.store.currentBatchId
  assert.notEqual(otherId, originalId)
  ctx.store.setBatchJianpuText('5 6 |', true)
  ctx.store.selectBatch(originalId)
  await nextTick()
  await ctx.restore(edited)
  await nextTick()
  assert.equal(ctx.store.currentBatchHasUnsavedChanges, false)
  assert.equal(ctx.store.isBatchUnsaved(otherId), true)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  assert.equal(ctx.store.batchJianpuTextFor(otherId), '5 6 |')
})
