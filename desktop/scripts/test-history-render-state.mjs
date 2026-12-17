import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'
import { setup, before, edited, transposed, deferred, settle, convertViewFunction } from './lib/history-fixture.mjs'
import { createRequire } from 'node:module'
const require = createRequire(import.meta.url)
import { reactive, ref, watch } from 'vue'
const { createPinia, setActivePinia } = require('pinia')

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
  const { publicationKey } = createLoader({})('utils/jianpuLayout.ts')
  const get = ctx.historyApi.get
  ctx.historyApi.get = async () => {
    const result = await get()
    result.data.render_layout_key = publicationKey(layout, ctx.settings, 1)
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
  const savedResets = []
  const missingRenderIds = ref(new Set())
  const layout = load('utils/jianpuLayout.ts')
  const { parseJianpuPageSections } = load('utils/jianpuPageSections.ts')
  const layoutConfig = ref(makeLayoutConfig())
  const layoutKey = layout.jianpuLayoutConfigKey(layoutConfig.value)
  const workspacePersistence = load('composables/persistence/coordinator.ts').createWorkspacePersistence({
    async saveBatch(id, request) {
      savedResets.push(request)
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
      cancel() {},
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
  const scope = effectScope()
  t.after(() => scope.stop())
  const commands = createLoader({
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/settings': { useSettingsStore: () => bindings.settings },
    '../stores/log': { useLogStore: () => bindings.log },
    '../api/convert': { convertApi: bindings.convertApi },
    '../api/client': { requireData: bindings.requireData },
    'naive-ui': { useMessage: () => bindings.message },
    '../i18n': { t: bindings.t },
  })('composables/useWorkspaceCommands.ts')
  const actions = scope.run(() => commands.useWorkspaceCommands({
    ...bindings, publication: { ...bindings, setFinalSvgFileIds }, journal: {}, outputErrors: {},
  }))
  const toggle = scope.run(() => convertViewFunction(
    'showRenderView', { ...bindings, setFinalSvgFileIds, canRenderCurrentScore: ref(true) },
    ['activateRenderView', 'automaticRenderRevision', 'generateFinalPreview', 'renderFinalBatch', 'renderInputRevision', 'applyFinalBatch', 'currentPageSvgIds', 'syncCurrentPageSvgPreview'],
    ['automaticRenderRevision', '() => store.svgFileIds', '() => store.currentBatchRenderPageFileIds'],
  ))

  bindings.deletedEntityIds.value.add('note')
  bindings.candidateSelections.value = { note: 'sharp' }
  const original = store.currentBatchJianpuText
  await actions.resetAll()
  assert.equal(actions.recognitionDiff.value.original, edited)
  assert.match(actions.recognitionDiff.value.proposed, /^1=C/m)
  assert.equal(store.isBusy, false)
  assert.equal(store.currentBatchJianpuText, original)
  assert.deepEqual(finalSvgFileIds.value, ['old-render'])
  actions.rejectPendingRecognitionResults()
  assert.equal(actions.recognitionDiff.value, null)
  assert.deepEqual(savedResets, [])
  assert.deepEqual([...bindings.deletedEntityIds.value], ['note'])
  assert.deepEqual(bindings.candidateSelections.value, { note: 'sharp' })
  assert.equal(store.currentBatchJianpuText, original)
  assert.deepEqual(store.currentBatchRenderPageFileIds, ['old-render'])
  assert.equal(isViewingFinal.value, false)
  await actions.resetAll()
  const partialReset = actions.recognitionDiff.value.proposed.replace('1=C', '1=D')
  await actions.applyRecognitionDiffText(partialReset, actions.recognitionDiff.value.proposed)
  assert.equal(store.currentBatchJianpuText, partialReset)
  actions.rejectPendingRecognitionResults()
  assert.equal(actions.recognitionDiff.value, null)
  assert.equal(store.currentBatchJianpuText, original)
  await actions.resetAll()
  const partial = actions.recognitionDiff.value.proposed.replace('1=C', '1=D')
  await actions.applyRecognitionDiffText(edited, partial)
  await actions.acceptPendingRecognitionResults()
  assert.equal(store.currentBatchJianpuText, partial)
  assert.deepEqual(savedResets, [])
  assert.deepEqual([...bindings.deletedEntityIds.value], ['note'])
  bindings.jianpuText.value = partial
  await settle()
  await actions.resetAll()
  await actions.acceptPendingRecognitionResults()
  assert.equal(actions.recognitionDiff.value, null)
  assert.equal(savedResets.length, 1)
  assert.equal(bindings.deletedEntityIds.value.size, 0)
  assert.deepEqual(bindings.candidateSelections.value, {})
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
