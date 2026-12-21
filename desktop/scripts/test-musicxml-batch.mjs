import { createLoader } from './lib/load-source.mjs'
import { componentSources } from './lib/component-sources.mjs'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

const directory = new URL('../src/renderer/src/utils/', import.meta.url)
function compile(name, imports = {}) {
  let source = fs.readFileSync(new URL(`${name}.ts`, directory), 'utf8')
  for (const [from, to] of Object.entries(imports)) source = source.replace(`from '${from}'`, `from '${to}'`)
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  })
  return `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
}

const { errorNotice } = await import(compile('../i18n/notice'))
const sections = compile('jianpuPageSections', { './jianpuSyntax': compile('jianpuSyntax') })
const { composeJianpuPageText, restoreJianpuPageText } = await import(sections)
const { clearedTranscriptionPageIds, musicXmlBatchExpectation, planMusicXmlBatch, precedingMusicXmlPages, readyMusicXmlBatch, sameMusicXmlBatchSources } = await import(
  compile('musicXmlBatch', { './jianpuPageSections': sections }),
)
const { buildBatchPersistenceSnapshot } = await import(
  compile('historySavePayload', { './jianpuPageSections': sections }),
)
const { isLiveRecognitionSubmitting, trackLiveRecognitionSubmission } = await import(
  compile('liveRecognitionState'),
)

test('a reopened recognition page waits for an in-flight submission to become recoverable', async () => {
  const view = new URL('../src/renderer/src/views/RecognizeView.vue', import.meta.url)
  const script = componentSources(view).script
  const ast = ts.createSourceFile('RecognizeView.ts', script, ts.ScriptTarget.Latest, true)
  const names = new Set(['submitRecognitionTask', 'resumeInterruptedRecognitionTasks'])
  const bodies = ast.statements
    .filter(node => ts.isFunctionDeclaration(node) && names.has(node.name?.text))
    .map(node => node.getText(ast)).join('\n')
  const { outputText } = ts.transpileModule(bodies, {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  })
  let finishRequest, finishSave
  const request = new Promise(resolve => { finishRequest = resolve })
  const saving = new Promise(resolve => { finishSave = resolve })
  const stale = { id: 'restored', historyPageId: 91, status: 'processing', taskId: '' }
  const resumed = []
  const store = {
    currentBatchPages: [stale],
    beginBackgroundTask() {},
    endBackgroundTask() {},
    patchPageByHistoryPageId(id, patch) {
      if (id !== stale.historyPageId) return false
      Object.assign(stale, patch)
      return true
    },
  }
  const bind = (ownedTaskIds) => {
    const bindings = {
      store, ownedTaskIds, ownedLiveRecognitionPageIds: new Set(), resumingTaskIds: new Set(),
      readyOmrPages: new Map(), recognitionControl: action => action(),
      liveRecognitionTaskPatch: () => ({}), isLiveRecognitionSubmitting, trackLiveRecognitionSubmission,
      recognitionUnmounted: false, persistRecognitionTaskId: () => saving,
      updateLiveRecognitionPage() {},
      failInterruptedSubmission() { assert.fail('in-flight submission marked interrupted') },
      resumeInterruptedRecognitionTask: async (_page, id) => { resumed.push(id) },
    }
    return new Function(...Object.keys(bindings),
      outputText + '\nreturn { submitRecognitionTask, resumeInterruptedRecognitionTasks }')(...Object.values(bindings))
  }
  const original = bind(new Set())
  const reopened = bind(new Set())
  const pending = original.submitRecognitionTask({ pageId: 'original' }, 91, () => request)
  await reopened.resumeInterruptedRecognitionTasks()
  finishRequest({ task_id: 'task-91' })
  await Promise.resolve()
  await reopened.resumeInterruptedRecognitionTasks()
  assert.equal(stale.taskId, '')
  finishSave()
  await pending
  await reopened.resumeInterruptedRecognitionTasks()
  assert.deepEqual(resumed, ['task-91'])
})

const score = '1=C\n12/8\nw0 |'
const emptyXmlHash = createHash('sha256').update('').digest('hex')
const page = (id, changes = {}) => ({
  id: String(id), inputFileName: `page-${id}.png`, taskId: `task-${id}`,
  status: 'processing', musicxmlFileId: '', jianpuText: '', jianpuDirty: false,
  textAnchorBaselineText: '', historyPageId: id, historyBatchId: 1, ...changes,
})
const result = (id) => ({ taskId: `task-${id}`, result: { musicxml_file_id: `xml-${id}` } })

test('restored OMR results wait for the active tasks and are converted in source order', () => {
  const pages = [page(1), page(2), page(3)]
  const ready = new Map([['3', result(3)], ['2', result(2)]])
  assert.equal(readyMusicXmlBatch(pages, ready), null)
  ready.set('1', { ...result(1), taskId: 'superseded' })
  assert.equal(readyMusicXmlBatch(pages, ready), null)
  ready.set('1', result(1))
  const settled = readyMusicXmlBatch(pages, ready)
  const { inputs } = planMusicXmlBatch(pages, composeJianpuPageText(pages), settled)
  assert.deepEqual(inputs.map((p) => p.musicxml_file_id), ['xml-1', 'xml-2', 'xml-3'])
})

test('batch reconversion forwards OCR attachments from new and existing pages', () => {
  const title = { id: 'title', text: '原谱标题', role: 'title', anchor: { kind: 'score_start' } }
  const tempo = { id: 'tempo', text: '♩=84', role: 'expression', anchor: { kind: 'score_start' } }
  const pages = [page(1), page(2, {
    status: 'completed', taskId: '', jianpuText: score,
    textAnchorBaselineText: score, workingMusicxml: '<corrected/>', textAttachments: [tempo],
  })]
  const finished = result(1)
  finished.result.text_attachments = [title]
  const { inputs } = planMusicXmlBatch(pages, composeJianpuPageText(pages), new Map([['1', finished]]))

  assert.deepEqual(inputs.map((input) => input.text_attachments), [[title], [tempo]])
})

test('retry uses archived MusicXML and keeps earlier source edits as context', () => {
  const manual = '1=C\n4/4\n1 2 3 4 |'
  const pages = [
    page(1, { status: 'transcription_pending', taskId: '', musicxmlFileId: 'xml-1', jianpuText: score }),
    page(2, { status: 'transcription_pending', taskId: '', workingMusicxml: '<archived/>', jianpuText: score }),
  ]
  const text = composeJianpuPageText([{ ...pages[0], jianpuText: manual }, { ...pages[1], jianpuText: '' }])
  const options = new Map([['2', { polyphony_mode: 'preserve' }]])
  const { inputs, retainedIds } = planMusicXmlBatch(pages, text, new Map(), options)
  assert.deepEqual(inputs.map((item) => item.kind), ['musicxml', 'musicxml'])
  assert.equal(inputs[0].jianpu_text, manual)
  assert.equal(inputs[1].jianpu_text, undefined)
  assert.equal(inputs[1].working_musicxml, '<archived/>')
  assert.deepEqual(inputs[1].options, options.get('2'))
  assert.deepEqual([...retainedIds], ['1'])

  const snapshot = buildBatchPersistenceSnapshot({
    pages, jianpuText: text, renderPageFileIds: [], renderPageOcrTexts: [],
    renderOutputStale: true, renderLayoutKey: '', renderLayoutOverride: null, source: 'save',
  })
  assert.equal(snapshot.request.jianpu_text, text)
  assert.deepEqual(snapshot.request.pages.map((item) => item.jianpu_text), [score, score])
})

test('retry retains an intentionally blank page while converting the other page', () => {
  const pages = [1, 2].map((id) => page(id, {
    status: 'transcription_pending', taskId: '', workingMusicxml: '<archived/>',
    jianpuText: score, textAnchorBaselineText: score,
  }))
  const text = composeJianpuPageText(pages.map((item) => ({ ...item, jianpuText: '' })))
  const before = composeJianpuPageText([pages[0], { ...pages[1], jianpuText: '' }])
  assert.deepEqual(clearedTranscriptionPageIds(pages, before, text), ['1'])
  const { inputs, activeBodies, retainedIds } = planMusicXmlBatch(
    pages, text, new Map(), new Map(), new Set(['1']),
  )
  assert.deepEqual(inputs.map((input) => input.kind), ['musicxml', 'musicxml'])
  assert.deepEqual([...retainedIds], ['1'])
  assert.ok(activeBodies.every((body) => body.trim() === ''))
})

test('a failed page breaks context, replacement regenerates the automatic continuation', () => {
  const pages = [page(1), page(2, { status: 'failed' }), page(3, {
    status: 'completed', taskId: '', jianpuText: score,
    textAnchorBaselineText: score, workingMusicxml: '<corrected/>',
  })]
  const ready = new Map([['1', result(1)]])
  assert.equal(readyMusicXmlBatch(pages, ready), null)
  pages[1].taskId = ''
  const text = composeJianpuPageText(pages)
  const { inputs } = planMusicXmlBatch(pages, text, readyMusicXmlBatch(pages, ready))
  assert.deepEqual(inputs.map((p) => p.kind), ['musicxml', 'gap', 'musicxml'])
  assert.equal(inputs[2].working_musicxml, '<corrected/>')
  assert.equal(precedingMusicXmlPages(pages, text, 2)[1].kind, 'gap')

  pages[0] = page(1, { status: 'completed', taskId: '', jianpuText: score, textAnchorBaselineText: score })
  pages[1] = page(2)
  ready.clear()
  ready.set('2', result(2))
  const previousOptions = { target_key: 'G', polyphony_mode: 'preserve' }
  const repaired = planMusicXmlBatch(
    pages, composeJianpuPageText(pages), readyMusicXmlBatch(pages, ready), new Map([['3', previousOptions]]),
  )
  assert.deepEqual(repaired.inputs.map((p) => p.kind), ['text', 'musicxml', 'musicxml'])
  assert.deepEqual(repaired.inputs[2].options, previousOptions)
})

test('an edited page remains the context while its new candidate is persisted separately', () => {
  const manual = `tempo=115\n${score}`
  const before = [page(1, { jianpuText: score, textAnchorBaselineText: score }), page(2)]
  const text = composeJianpuPageText([{ ...before[0], jianpuText: manual }, before[1]])
  const { inputs, retainedIds } = planMusicXmlBatch(before, text, new Map([['1', result(1)]]))
  assert.equal(inputs[0].jianpu_text, manual)
  assert.deepEqual([...retainedIds], ['1'])
  const candidate = '1=C\n12/8\nw1. |'
  const snapshot = buildBatchPersistenceSnapshot({
    pages: [{ ...before[0], jianpuText: candidate, status: 'completed', taskId: '' }, before[1]],
    jianpuText: text, renderPageFileIds: [], renderPageOcrTexts: [],
    renderOutputStale: true, renderLayoutKey: '', renderLayoutOverride: null,
    source: 'save', pendingPageIds: retainedIds,
  })
  assert.equal(snapshot.request.jianpu_text, text)
  assert.equal(snapshot.request.pages[0].jianpu_text, candidate)
  assert.deepEqual(snapshot.request.pending_jianpu_page_ids, [1])
})

test('an in-flight result cannot use a different order, task or correction', () => {
  const pages = [page(1), page(2)]
  assert.equal(sameMusicXmlBatchSources(pages, [...pages]), true)
  assert.equal(sameMusicXmlBatchSources(pages, [...pages].reverse()), false)
  assert.equal(sameMusicXmlBatchSources(pages, [pages[0], page(2, { taskId: 'retried' })]), false)
  assert.equal(sameMusicXmlBatchSources(pages, [pages[0], page(2, { workingMusicxml: '<corrected/>' })]), false)
})

function bindRecognitionFunctions(bindings) {
  const stubs = {
    'api/history': { historyApi: bindings.historyApi },
    'api/client': { requireData: bindings.requireData, ApiError: Error },
    'api/convert': { convertApi: bindings.convertApi },
    'api/recognition': { recognitionApi: bindings.recognitionApi },
    'utils/historyEvents': { notifyHistoryUpdated() {}, notifyHistoryPagePatched() {} },
    'utils/historyPageState': { historyPagePatchFromPage: p => p },
    'utils/jianpuTextState': { hashJianpuText: bindings.hashJianpuText },
    'utils/textAnchorTracking': { reconcileTextAnchors: bindings.reconcileTextAnchors },
  }
  const load = createLoader({
    ...Object.fromEntries(Object.entries(stubs).flatMap(([mod, stub]) => [
      ['../' + mod, stub], ['../../' + mod, stub],
    ])),
    '../stores/workspace': { useWorkspaceStore: () => bindings.store },
    '../stores/settings': { useSettingsStore: () => bindings.settings },
    '../stores/log': { useLogStore: () => bindings.log },
    'naive-ui': { useMessage: () => bindings.message },
    '../i18n': { t: bindings.t },
  })
  return load('composables/useBatchTranscription.ts').useBatchTranscription(bindings).stagePipelineResult
}

test('workbench finalizes out-of-order OMR tasks and stages results when the editor changes mid-request', async () => {
  const pages = [page(1, { batchId: 'batch' }), page(2, { batchId: 'batch' })]
  const original = composeJianpuPageText(pages)
  const manual = composeJianpuPageText([{ ...pages[0], jianpuText: 'tempo=115\n1=C\n12/8\nw0 |' }, pages[1]])
  const history = {
    pages: pages.map((p) => ({
      id: p.historyPageId, task_id: p.taskId, jianpu_text: '', working_musicxml_sha256: emptyXmlHash,
    })),
    jianpu_text: original,
  }
  let editable = original
  let revision = 0
  const saved = []
  const requests = []
  const pending = new Set()
  const errors = []
  const preview = []
  const stage = bindRecognitionFunctions({
    isClosed: () => false,
    batchPagesForPage: () => pages.slice(),
    store: {
      pages, batchJianpuTextFor: () => editable, captureBatchChangeRevision: () => revision,
      isBatchJianpuDirty: () => revision > 0, batchJianpuPendingPageIdsFor: () => [...pending],
      batchRenderPageOcrTextsFor: () => [], batchLayoutOverrideFor: () => null,
      setBatchJianpuText: (text) => { editable = text }, setBatchRenderPageFileIds() {},
      patchPageById: (id, patch) => { pages[pages.findIndex((p) => p.id === id)] = patch },
      markBatchJianpuPagePending: (id) => pending.add(id),
    },
    historyApi: {
      get: async () => history,
      saveBatch: async (_id, req) => { saved.push(req); return history },
    },
    recognitionApi: { phase: async () => ({ data: { ok: true } }) },
    recognitionControl: (action) => action(),
    convertApi: {
      async musicxmlBatchToJianpu(req) {
        requests.push(req)
        if (requests.length === 1) {
          editable = manual
          revision += 1
        }
        return { pages: req.pages.map((p) => ({ page_id: p.page_id, jianpu_text: score })) }
      },
    },
    requireData: value => value,
    hashJianpuText: async () => 'hash', reconcileTextAnchors: () => ({ reconciled: true, anchors: [] }),
    settings: {}, log: { addLog() {} }, message: { error: (error) => errors.push(error) },
    t: (_key, values) => values?.detail,
    markPageProcessing() {}, clearOwnedLiveRecognitionPage() {},
    maybeRenderCompletedBatchForPage: (id) => preview.push(id),
  })
  const complete = (id) => stage({ pageId: String(id) }, `task-${id}`, {
    musicxml_file_id: `xml-${id}`, jianpu_text: score,
    svg_file_id: 'svg', render_pages: [{ svg_file_id: 'svg', ocr_text: '识别文字' }],
  })
  await complete(2)
  assert.deepEqual(requests, [])
  await complete(1)
  assert.deepEqual(errors, [])
  assert.equal(requests.length, 2)
  assert.deepEqual(requests[1].pages.map((p) => p.page_id), ['1', '2'])
  assert.match(requests[1].pages[0].jianpu_text, /tempo=115/)
  assert.equal(saved.length, 1)
  assert.equal(saved[0].jianpu_text, original)
  assert.deepEqual(saved[0].pending_jianpu_page_ids, [1, 2])
  assert.deepEqual(saved[0].expected.pages.map((p) => p.task_id), ['task-1', 'task-2'])
  assert.equal(editable, manual)
  assert.deepEqual(pages.map((p) => p.taskId), ['', ''])
  assert.deepEqual([...pending], ['1', '2'])
  assert.deepEqual(pages.map(p => p.ocrText), ['识别文字', '识别文字'])
  assert.deepEqual(preview, ['1'])
})

function publicationFixture({ diagnostics = [], validate, save, render } = {}) {
  const source = componentSources(new URL('../src/renderer/src/views/RecognizeView.vue', import.meta.url)).script
  const start = source.indexOf('function publicationInputRevision(')
  const end = source.indexOf('async function clearBatchRenderPagesForTargets(', start)
  const { outputText } = ts.transpileModule(source.slice(start, end), {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  })
  const requests = []
  const saves = []
  const applied = []
  const statuses = new Map()
  const pages = Array.from({ length: 6 }, (_, index) => page(index + 1, {
    batchId: 'six', status: 'completed', jianpuText: score, taskId: '',
    musicxmlFileId: 'xml-' + index, textHash: 'hash-' + index,
  }))
  let text = composeJianpuPageText(pages)
  const saved = {
    jianpu_text: text, render_state_revision: 'saved-43',
    pages: pages.map((item) => ({
      id: item.historyPageId, task_id: '', musicxml_file_id: item.musicxmlFileId, text_hash: item.textHash,
    })),
  }
  const store = {
    pages, currentBatchId: 'six', captureBatchChangeRevision: () => 0,
    batchJianpuTextFor: () => text,
    batchJianpuPendingPageIdsFor: () => [], batchLayoutOverrideFor: () => null,
    setBatchRenderPageFileIds: (ids, batchId) => applied.push({ ids, batchId }),
    setBatchRenderPageOcrTexts() {}, markBatchRenderPageOcrClean() {},
  }
  const inputs = {
    store, settings: { polyphonyMode: 'preserve', targetKey: 'C' }, instrumentProfile: { value: 'general' },
    publicationNotation: createLoader({})('utils/jianpuLayout.ts').publicationNotation,
    resolveJianpuLayoutConfig: () => ({}), publicationKey: () => 'layout',
    batchPagesForPage: () => pages, historyBatchIdForPages: () => 43,
    isRecognitionBatchReadyForRender: (statuses) => statuses.every((status) => status === 'completed'),
    batchRenderInFlight: new Map(), recognitionWaitControllers: new Set(), isClosed: () => false,
    publicationStatuses: statuses, syncBatchJianpuTextForPage() {}, restoreJianpuPageText,
    publicationStatusText: (status) => status.phase,
    buildBatchRenderRequests: (items) => items.map((item) => ({ jianpu_text: item.jianpuText })),
    batchRenderPageOcrTextsForRequest: () => [], renderResponsePageOcrTexts: () => [],
    instrumentProfileFromText: () => null, requireData: (response) => response,
    syntaxApi: { validate: (request) => {
      assert.equal(request.purpose, 'publication')
      return validate?.() ?? { diagnostics }
    } },
    renderApi: { batchA4: (request) => {
      requests.push(request)
      return render?.() ?? { pages: [{ svg_file_id: 'a4', layout_key: 'layout' }] }
    } },
    historyApi: {
      get: () => saved,
      updateRenderState: (_id, request) => {
        saves.push(request)
        return save?.() ?? {}
      },
    },
    notifyHistoryUpdated() {}, log: { addLog() {} }, t: (key) => key,
    isRenderAborted: () => false, errorNotice,
  }
  const generate = new Function(...Object.keys(inputs), outputText + '\nreturn maybeRenderCompletedBatchForPage')(...Object.values(inputs))
  return {
    generate: () => generate('1', saved), statuses, requests, saves, applied, store,
    edit: () => { text += '\n1 2 3 4 |' },
    persistCorrection: () => {
      text += '\n1 2 3 4 |'
      saved.jianpu_text = text
      saved.render_state_revision = 'corrected-43'
    },
  }
}

test('publication errors preserve the recognition results and a saved correction can be rendered', async () => {
  const firstError = { severity: 'error', line: 9, message: 'Voice and Piano have different measure counts' }
  let diagnostics = [firstError, { severity: 'warning' }]
  const run = publicationFixture({ validate: () => ({ diagnostics }) })
  await run.generate()
  assert.deepEqual(run.statuses.get('six').status, { phase: 'blocked', errorCount: 1, firstError })
  assert.deepEqual(run.requests, [])
  assert.deepEqual(run.saves, [])
  assert.deepEqual(run.applied, [])
  run.persistCorrection()
  diagnostics = []
  await run.generate()
  assert.equal(run.saves[0].expected_render_state_revision, 'corrected-43')
  assert.equal(run.requests[0].polyphony_mode, 'preserve')
  assert.equal(run.requests[0].target_key, 'C')
  assert.equal(run.statuses.get('six').status.phase, 'done')
})

test('warnings permit strict rendering and completion waits for the saved render state', async () => {
  let beginSave
  let finishSave
  const saving = new Promise((resolve) => { beginSave = resolve })
  const persisted = new Promise((resolve) => { finishSave = resolve })
  const run = publicationFixture({
    diagnostics: [{ severity: 'warning' }],
    save: () => { beginSave(); return persisted },
  })
  const pending = run.generate()
  await saving
  assert.equal(run.statuses.get('six').status.phase, 'checking')
  assert.equal(run.requests[0].strict_syntax, true)
  assert.equal(run.requests[0].pages.length, 6)
  assert.equal(run.saves[0].expected_render_state_revision, 'saved-43')
  assert.deepEqual(run.applied, [])
  run.store.currentBatchId = 'other'
  finishSave({})
  await pending
  assert.deepEqual(run.applied, [{ ids: ['a4'], batchId: 'six' }])
  assert.deepEqual(run.statuses.get('six').status, { phase: 'done', warningCount: 1 })
})

test('changes during validation invalidate automatic publication', async () => {
  const run = publicationFixture({ validate: () => { run.edit(); return { diagnostics: [] } } })
  await run.generate()
  assert.deepEqual(run.requests, [])
  assert.equal(run.statuses.has('six'), false)
})

test('an edit during render-state persistence keeps the older response out of the workspace', async () => {
  const run = publicationFixture({ save: () => { run.edit() } })
  await run.generate()
  assert.equal(run.saves.length, 1)
  assert.deepEqual(run.applied, [])
  assert.equal(run.statuses.has('six'), false)
})

test('render or save failure keeps the result out of the final preview', async () => {
  for (const stage of ['render', 'save']) {
    const run = publicationFixture({ [stage]: () => { throw new Error(stage + ' failed') } })
    await run.generate()
    assert.deepEqual(run.statuses.get('six').status, { phase: 'failed', detail: { key: 'issue.operation', detail: stage + ' failed' } })
    assert.deepEqual(run.applied, [])
  }
})

test('a failed transcription never overwrites corrected MusicXML when retrying a history conflict', async () => {
  const source = page(1, { batchId: 'batch', inputFileId: 'file', sourceRotation: 0 })
  const saved = []
  let version = 'first'
  const historyApi = {
    get: async () => ({ pages: [{
      id: 1, task_id: source.taskId, input_file_id: 'file', source_rotation: 0,
      working_musicxml_sha256: version,
    }] }),
    saveBatch: async (_, req) => {
      saved.push(req)
      version = 'edited'
      return { error: { code: 'history_write_conflict' } }
    },
  }
  const load = createLoader({
    '../../api/history': { historyApi },
    '../../api/client': { requireData: request => request },
    '../../utils/historyEvents': {}, '../../utils/historyPageState': {},
  })
  const { saveUntranscribedPages } = load('composables/recognition/pendingTranscriptions.ts')
  const accepted = await saveUntranscribedPages({
    batchPagesForPage: () => [source], isClosed: () => false,
    readyOmrPages: new Map([['1', { taskId: source.taskId, result: {
      jianpu_text: score, musicxml_text: '<before/>', render_pages: [{ ocr_text: '歌词' }],
    } }]]),
  }, '1', 'batch', { key: 'issue.operation' })
  assert.equal(accepted, 0)
  assert.equal(saved.length, 1)
  assert.equal(saved[0].pages[0].working_musicxml, '<before/>')
  assert.equal(saved[0].pages[0].status, 'transcription_pending')
})

test('later instrument names include earlier unedited XML pages but preserve edited text', () => {
  const source = { status: 'completed', jianpuText: score, textAnchorBaselineText: score, workingMusicxml: '<score/>' }
  const pages = [page(1, source), page(2, { ...source, jianpuDirty: true }), page(3)]
  const finished = result(3)
  finished.result.text_attachments = [{ id: 'part-name:P1', role: 'instrument', text: 'Oboe' }]
  const { inputs } = planMusicXmlBatch(pages, composeJianpuPageText(pages), new Map([['3', finished]]))
  assert.deepEqual(inputs.map(input => input.kind), ['musicxml', 'text', 'musicxml'])
  assert.equal(inputs[1].jianpu_text, score)
})

test('a second OMR result needs review even when the first score was never edited', async () => {
  const pages = [page(1, { batchId: 'batch' })]
  let editable = composeJianpuPageText(pages)
  const pending = new Set()
  const saved = []
  let candidate = score
  const stage = bindRecognitionFunctions({
    isClosed: () => false, batchPagesForPage: () => pages.slice(),
    store: {
      pages, batchJianpuTextFor: () => editable, captureBatchChangeRevision: () => 0,
      isBatchJianpuDirty: () => false, batchJianpuPendingPageIdsFor: () => [...pending],
      batchRenderPageOcrTextsFor: () => [], batchLayoutOverrideFor: () => null,
      setBatchJianpuText(text) { editable = text; pending.clear() },
      setBatchRenderPageFileIds() {}, patchPageById(_id, patch) { pages[0] = patch },
      markBatchJianpuPagePending: id => pending.add(id),
    },
    historyApi: {
      get: async () => ({
        jianpu_text: editable, pages: [{ id: 1, task_id: pages[0].taskId,
          musicxml_file_id: pages[0].musicxmlFileId, jianpu_text: pages[0].jianpuText,
          working_musicxml_sha256: emptyXmlHash }],
      }),
      saveBatch: async (_id, req) => { saved.push(req); return req },
    },
    recognitionApi: { phase: async () => ({ data: { ok: true } }) },
    recognitionControl: action => action(),
    convertApi: { musicxmlBatchToJianpu: async () => ({ pages: [{ page_id: '1', jianpu_text: candidate }] }) },
    requireData: value => value, hashJianpuText: async () => 'hash',
    reconcileTextAnchors: () => ({ reconciled: true, anchors: [] }),
    settings: {}, log: { addLog() {} }, message: { error: assert.fail }, t: (key, params) => JSON.stringify(params ?? key),
    markPageProcessing() {}, clearOwnedLiveRecognitionPage() {}, maybeRenderCompletedBatchForPage() {},
  })
  async function recognize(taskId) {
    Object.assign(pages[0], { status: 'processing', taskId })
    await stage({ pageId: '1' }, taskId, { musicxml_file_id: taskId, jianpu_text: candidate, render_pages: [] })
  }
  await recognize('audiveris')
  const original = editable
  assert.match(original, /w0 \|/)
  assert.deepEqual([...pending], [])
  await recognize('same-output')
  assert.equal(editable, original)
  assert.deepEqual([...pending], [])
  candidate = score.replace('w0', 'w5')
  await recognize('copista-28m-cuda')
  assert.equal(editable, original)
  assert.deepEqual([...pending], ['1'])
  assert.equal(saved[2].jianpu_text, original)
  assert.deepEqual(saved[2].pending_jianpu_page_ids, [1])
  assert.match(saved[2].pages[0].jianpu_text, /w5 \|/)
  assert.match(pages[0].jianpuText, /w5 \|/)
})
