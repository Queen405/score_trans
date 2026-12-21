import assert from 'node:assert/strict'
import { componentSources } from './component-sources.mjs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { createLoader } from './load-source.mjs'
import { makeLayoutConfig } from './jianpu-layout-fixture.mjs'

const require = createRequire(import.meta.url)
const { createRenderer, h, nextTick, reactive, ref, watch } = require('vue')
const { createPinia, setActivePinia } = require('pinia')
const root = fileURLToPath(new URL('../../src/renderer/src/', import.meta.url))
const before = '1=C\n4/4\n1 2 3 4 |'
const edited = '1=D\n4/4\n1 2 3 4 |'
const transposed = "1=D\n4/4\n7, #1 2 3 |"
const success = { data: { transposed_text: transposed }, error: null }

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
  const source = componentSources(path.join(root, 'views/ConvertView.vue')).script
  const ast = ts.createSourceFile('ConvertView.ts', source, ts.ScriptTarget.Latest, true)
  const load = createLoader()
  bindings = { ...load('i18n/notice.ts'), present: load('i18n/index.ts').present, ...bindings }
  const names = new Set([name, ...dependencies])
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
          render_layout_key: load('utils/jianpuLayout.ts').publicationKey(layoutOverride ?? settings.jianpuLayoutRequest, settings, 1),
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
      workspacePersistence: load('composables/persistence/coordinator.ts').createWorkspacePersistence(historyApi),
      isRenderAborted: () => false,
      t: load('i18n/index.ts').t,
    }, ['flushPendingEdits', 'handleMissingMusicxml'])
    restore = () => persist('restore')
  } else {
    const { isRenderLayoutStale, publicationKey } = load('utils/jianpuLayout.ts')
    const renderFinalBatch = async () => {
      renderRequests.push('render')
      if (renderGate) throw (await renderGate).error
      const ids = ['new-render-0']
      store.setBatchRenderPageFileIds(ids)
      return ids
    }
    const expandedBatchId = ref(20)
    const { useHistoryPageSelection, loadHistoryBatch } = load('composables/useHistoryPageSelection.ts')
    const selection = useHistoryPageSelection({
      expandedBatchId, hasPendingEditorAction: () => false, persistUnsavedBeforeReplace: async () => true,
    })
    const restorePage = convertViewFunction('handleRestorePage', {
      store, log, message, settings, nextTick, watch, renderFinalBatch, isRenderLayoutStale,
      expandedBatchId, expandedPages: ref([]), isViewingFinal,
      expandedBatchDetail: null, restoreSelection: 0, restoredPages: new Map(),
      finalRenderPageIndex: ref(0),
      currentLayoutKey: { get value() { return publicationKey(settings.jianpuLayoutRequest, settings, 1) } },
      persistUnsavedBeforeReplace: async () => true,
      fetchStableHistoryBatch: async () => (await historyApi.get()).data,
      filesApi: mocks[path.join(root, 'api/files.ts')].filesApi,
      ...mocks[path.join(root, 'api/client.ts')],
      historyApi,
      isRenderAborted: () => false, handleJianpuOutputBlocked: () => false,
      ...selection, loadHistoryBatch,
      historyPageNameClick: pageNameClick ?? null,
      flashCurrentPageSection() {},
      previousEngineRender,
      activateRenderView: () => { isViewingFinal.value = true },
      ...load('i18n/index.ts'),
    }, ['applyHistoryBatch'])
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


export { setup, root, before, edited, transposed, success, deferred, settle, convertViewFunction }
