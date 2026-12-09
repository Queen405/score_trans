import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'
import ts from 'typescript'
import { parse } from 'vue/compiler-sfc'

const directory = new URL('../src/renderer/src/utils/', import.meta.url)
function compile(name, imports = {}) {
  let source = fs.readFileSync(new URL(`${name}.ts`, directory), 'utf8')
  for (const [from, to] of Object.entries(imports)) source = source.replace(`from '${from}'`, `from '${to}'`)
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  })
  return `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
}

const sections = compile('jianpuPageSections', { './jianpuSyntax': compile('jianpuSyntax') })
const { composeJianpuPageText, ensureRecognizedPageTempoHeader, restoreJianpuPageText } = await import(sections)
const { musicXmlBatchExpectation, planMusicXmlBatch, precedingMusicXmlPages, readyMusicXmlBatch, sameMusicXmlBatchSources } = await import(
  compile('musicXmlBatch', { './jianpuPageSections': sections }),
)
const { buildBatchPersistenceSnapshot } = await import(
  compile('historySavePayload', { './jianpuPageSections': sections }),
)

const score = '1=C\n12/8\nw0 |'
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
  const path = new URL('../src/renderer/src/views/RecognizeView.vue', import.meta.url)
  const script = parse(fs.readFileSync(path, 'utf8')).descriptor.scriptSetup.content
  const ast = ts.createSourceFile('RecognizeView.ts', script, ts.ScriptTarget.Latest, true)
  const names = new Set(['stagePipelineResult', 'finalizeReadyMusicXmlBatch', 'finalizeMusicXmlSnapshot'])
  const declarations = ast.statements.filter((node) => ts.isFunctionDeclaration(node) && names.has(node.name.text))
  assert.equal(declarations.length, names.size)
  const { outputText } = ts.transpileModule(declarations.map((node) => node.getText(ast)).join('\n'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  })
  return new Function(...Object.keys(bindings), `${outputText}\nreturn stagePipelineResult;`)(...Object.values(bindings))
}

test('workbench finalizes out-of-order OMR tasks and stages results when the editor changes mid-request', async () => {
  const pages = [page(1, { batchId: 'batch' }), page(2, { batchId: 'batch' })]
  const original = composeJianpuPageText(pages)
  const manual = composeJianpuPageText([{ ...pages[0], jianpuText: 'tempo=115\n1=C\n12/8\nw0 |' }, pages[1]])
  const history = {
    pages: pages.map((p) => ({ id: p.historyPageId, task_id: p.taskId, jianpu_text: '' })),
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
    recognitionUnmounted: false, readyOmrPages: new Map(), omrFinalizationInFlight: new Map(),
    batchPagesForPage: () => pages.slice(), historyBatchIdForPages: () => 1,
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
    musicXmlBatchExpectation, planMusicXmlBatch, readyMusicXmlBatch, sameMusicXmlBatchSources,
    composeJianpuPageText, ensureRecognizedPageTempoHeader, restoreJianpuPageText,
    buildBatchPersistenceSnapshot, requireData: (value) => value,
    hashJianpuText: async () => 'hash', reconcileTextAnchors: () => ({ reconciled: true, anchors: [] }),
    splitJianpuAndOcr: (text) => ({ jianpuText: text, ocrText: '' }),
    settings: {}, log: { addLog() {} }, message: { error: (error) => errors.push(error) },
    t: (_key, values) => values?.detail, errorMessage: String, isPreviewable: () => true,
    markPageProcessing() {}, clearOwnedLiveRecognitionPage() {}, notifyHistoryUpdated() {},
    notifyHistoryPagePatched() {}, historyPagePatchFromPage: (p) => p,
    returnedPipelineOcrText: () => '', maybeRenderCompletedBatchForPage: (id) => preview.push(id),
  })
  const complete = (id) => stage({ pageId: String(id) }, `task-${id}`, {
    musicxml_file_id: `xml-${id}`, jianpu_text: score,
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
  assert.deepEqual(preview, ['1'])
})
