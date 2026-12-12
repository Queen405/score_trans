import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import ts from 'typescript'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))

function compileModule(sourcePath, replacements = []) {
  let compiled = ts.transpileModule(fs.readFileSync(sourcePath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
    fileName: sourcePath,
  }).outputText
  for (const [from, to] of replacements) compiled = compiled.replaceAll(from, to)
  return `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
}

const syntaxUrl = compileModule(path.resolve(here, '../src/renderer/src/utils/jianpuSyntax.ts'))
const sectionsUrl = compileModule(
  path.resolve(here, '../src/renderer/src/utils/jianpuPageSections.ts'),
  [["from './jianpuSyntax'", `from '${syntaxUrl}'`]],
)
const payloadUrl = compileModule(
  path.resolve(here, '../src/renderer/src/utils/historySavePayload.ts'),
  [["from './jianpuPageSections'", `from '${sectionsUrl}'`]],
)
const measureEditsUrl = compileModule(path.resolve(here, '../src/renderer/src/utils/measureEdits.ts'))
const persistenceUrl = compileModule(
  path.resolve(here, '../src/renderer/src/utils/workspacePersistence.ts'),
  [
    ["from './historySavePayload'", `from '${payloadUrl}'`],
    ["from './measureEdits'", `from '${measureEditsUrl}'`],
  ],
)
const { createWorkspacePersistence } = await import(persistenceUrl)

function page(index, historyBatchId = 10) {
  return {
    id: `local-${index}`,
    batchId: 'local-batch',
    historyPageId: historyBatchId ? 100 + index : null,
    historyBatchId,
    taskId: '',
    inputFileName: `page-${index}.png`,
    inputFileId: `input-${index}`,
    musicxmlFileId: '',
    jianpuText: `${index} |`,
    ocrText: '',
    textAttachments: [],
    svgFileId: '',
    overlayFileId: '',
    sourceMapFileId: '',
    textHash: '',
    textAnchors: [],
    textAnchorBaselineText: `baseline-${index}`,
    textAnchorBaselineAnchors: [{
      source_id: `source-${index}`,
      start_utf16: 0,
      end_utf16: 1,
      role: 'note',
      valid: true,
    }],
    status: 'completed',
    errorMessage: '',
    omrFileId: '',
    originalMusicxml: '',
    workingMusicxml: '',
    deletedSourceIds: [],
  }
}

function response(id, pages) {
  return {
    id,
    created_at: '',
    page_count: pages.length,
    status: 'completed',
    jianpu_text: 'batch-text',
    render_page_file_ids: [],
    render_page_ocr_texts: [],
    render_output_stale: true,
    render_layout_key: '',
    render_layout_override: null,
    pages: pages.map((item, index) => ({
      id: 100 + index,
      batch_id: id,
      input_file_name: item.inputFileName,
      input_file_id: item.inputFileId,
      task_id: '',
      musicxml_file_id: '',
      jianpu_text: item.jianpuText,
      ocr_text: '',
      text_attachments: [],
      text_anchor_baseline_text: item.textAnchorBaselineText,
      text_anchor_baseline_anchors: item.textAnchorBaselineAnchors,
      svg_file_id: '',
      status: 'completed',
      error_message: '',
    })),
  }
}

function fakeStore(pages) {
  const acknowledgements = []
  const patches = []
  const unpersistableBatches = []
  return {
    pages,
    currentBatchId: 'local-batch',
    batches: [{ id: 'local-batch', pages }],
    batchJianpuTextFor: () => 'batch-text',
    batchRenderPageOcrTextsFor: () => [],
    batchRenderPageFileIds: { 'local-batch': [] },
    batchRenderOutputStale: { 'local-batch': true },
    batchRenderLayoutKeys: { 'local-batch': '' },
    batchLayoutOverrides: { 'local-batch': null },
    captureBatchChangeRevision: () => ({ jianpu: 1, ocr: 2, attachments: 3, layout: 4 }),
    acknowledgeBatchChanges: (...args) => acknowledgements.push(args),
    isBatchUnsaved: () => true,
    hasUnsavedChanges: false,
    patchPageById: (id, patch) => patches.push([id, patch]),
    setBatchRenderPageFileIds: () => {},
    setBatchRenderPageOcrTexts: () => {},
    setBatchLayoutOverride: () => {},
    markBatchUnpersistable: (batchId) => unpersistableBatches.push(batchId),
    acknowledgements,
    patches,
    unpersistableBatches,
  }
}

test('handwritten saves share the first history batch across save entry points', async () => {
  const draft = {
    ...page(0, null), manualJianpu: true, inputFileId: '', batchId: 'manual-draft',
  }
  const store = fakeStore([draft])
  const before = "// @page 1\n1 2 3 4 |\n// @page 2\n5 6 7 1' |"
  const after = before.replace('5 6', '6 6')
  let text = before
  let revision = 1
  const renderFiles = []
  store.batchRenderPageFileIds[draft.batchId] = ['initial']
  store.batchJianpuTextFor = () => text
  store.captureBatchChangeRevision = () => ({ jianpu: revision, ocr: 0, attachments: 0, layout: 0 })
  store.patchPageById = (_, patch) => Object.assign(draft, patch)
  store.setBatchRenderPageFileIds = (files) => renderFiles.push(files)
  let releaseCreate
  const firstResponse = new Promise((resolve) => { releaseCreate = resolve })
  const calls = []
  function saved(jianpuText, fileId) {
    const result = response(14, [{ ...draft, jianpuText }])
    result.jianpu_text = jianpuText
    result.render_page_file_ids = [fileId]
    result.pages[0].musicxml_file_id = fileId
    result.pages[0].working_musicxml = `<score-partwise id="${fileId}"/>`
    return { data: result, error: null }
  }
  const client = {
    create(request) {
      calls.push('create')
      assert.equal(request.manual_jianpu_id, 'manual-draft')
      assert.equal(request.pages[0].jianpu_text, before)
      return firstResponse
    },
    async saveBatch(id, request) {
      calls.push('update')
      assert.equal(id, 14)
      assert.equal(request.pages[0].jianpu_text, after)
      return saved(after, 'updated')
    },
  }
  const first = createWorkspacePersistence(client).saveBatch(store, draft.batchId)
  text = after
  revision++
  const second = createWorkspacePersistence(client).saveBatch(store, draft.batchId)
  assert.deepEqual(calls, ['create'])
  releaseCreate(saved(before, 'initial'))

  await Promise.all([first, second])
  assert.deepEqual(calls, ['create', 'update'])
  assert.deepEqual(renderFiles, [['updated']])
  assert.equal(draft.historyBatchId, 14)
  assert.equal(draft.musicxmlFileId, 'updated')
  assert.equal(store.acknowledgements[0][0].jianpu, 1)
  assert.equal(store.acknowledgements[1][0].jianpu, 2)
})

test('retrying handwritten creation saves layout edits even when the score text is unchanged', async () => {
  const draft = { ...page(0, null), manualJianpu: true, inputFileId: '' }
  const store = fakeStore([draft])
  const layout = { jianpu_content_scale_percent: 110 }
  store.batchLayoutOverrides[draft.batchId] = layout
  store.patchPageById = (_, patch) => Object.assign(draft, patch)
  const calls = []
  const persistence = createWorkspacePersistence({
    async create(request) {
      calls.push('create')
      assert.deepEqual(request.render_layout_override, layout)
      return { data: response(14, [draft]), error: null }
    },
    async saveBatch(id, request) {
      calls.push('update')
      assert.equal(id, 14)
      assert.equal(request.jianpu_text, 'batch-text')
      assert.deepEqual(request.render_layout_override, layout)
      return { data: { ...response(id, [draft]), render_layout_override: layout }, error: null }
    },
  })

  const saved = await persistence.saveBatch(store, draft.batchId)
  assert.deepEqual(calls, ['create', 'update'])
  assert.deepEqual(saved.render_layout_override, layout)
  assert.equal(store.acknowledgements.length, 1)
})

test('existing batch save uses one atomic request and acknowledges captured revisions', async () => {
  const pages = [page(0), page(1)]
  const store = fakeStore(pages)
  const calls = []
  const persistence = createWorkspacePersistence({
    saveBatch: async (id, request) => {
      calls.push([id, request])
      return { data: response(id, pages), error: null }
    },
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await persistence.saveBatch(store, 'local-batch')

  assert.equal(calls.length, 1)
  assert.equal(calls[0][0], 10)
  assert.equal(calls[0][1].pages[1].text_anchor_baseline_text, 'baseline-1')
  assert.deepEqual(store.acknowledgements[0], [
    { jianpu: 1, ocr: 2, attachments: 3, layout: 4 },
    undefined,
    'local-batch',
  ])
})

test('save-all refuses to finish when an edit remains after the batch pass', async () => {
  const pages = [page(0)]
  const store = fakeStore(pages)
  store.hasUnsavedChanges = true
  store.isBatchUnsaved = () => false
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await assert.rejects(
    persistence.saveAllUnsavedBatches(store),
    /New edits were made while saving/,
  )
})

test('replacement save defers an unbound edit instead of blocking history restore', async () => {
  const store = fakeStore([])
  store.currentBatchId = null
  store.batches = []
  store.hasUnsavedChanges = true
  store.isBatchUnsaved = () => false
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  const result = await persistence.saveAllUnsavedBatches(store, { mode: 'discard' })

  assert.deepEqual(result, { savedBatchIds: [], deferredDiscard: true })
})

test('replacement save defers a missing history batch without acknowledging its edits', async () => {
  const pages = [page(0)]
  const store = fakeStore(pages)
  store.hasUnsavedChanges = true
  const persistence = createWorkspacePersistence({
    saveBatch: async () => ({
      data: null,
      error: Object.assign(new Error('Batch not found'), { status: 404 }),
    }),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  const result = await persistence.saveAllUnsavedBatches(store, { mode: 'discard' })

  assert.deepEqual(result, { savedBatchIds: [], deferredDiscard: true })
  assert.deepEqual(store.acknowledgements, [])
  assert.deepEqual(store.unpersistableBatches, ['local-batch'])
})

test('strict save still rejects a missing history batch', async () => {
  const pages = [page(0)]
  const store = fakeStore(pages)
  store.hasUnsavedChanges = true
  const persistence = createWorkspacePersistence({
    saveBatch: async () => ({
      data: null,
      error: Object.assign(new Error('Batch not found'), { status: 404 }),
    }),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await assert.rejects(
    persistence.saveAllUnsavedBatches(store),
    /Batch not found/,
  )
  assert.deepEqual(store.acknowledgements, [])
  assert.deepEqual(store.unpersistableBatches, ['local-batch'])
})

test('replacement save does not swallow a 404 while creating a draft batch', async () => {
  const pages = [page(0, null)]
  const store = fakeStore(pages)
  store.hasUnsavedChanges = true
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => ({
      data: null,
      error: Object.assign(new Error('Not found'), { status: 404 }),
    }),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await assert.rejects(
    persistence.saveAllUnsavedBatches(store, { mode: 'discard' }),
    /Not found/,
  )
})

test('replacement save skips one missing batch and still saves another dirty batch', async () => {
  const missingPage = { ...page(0, 10), id: 'missing-page', batchId: 'missing-batch' }
  const validPage = {
    ...page(1, 20),
    id: 'valid-page',
    batchId: 'valid-batch',
    historyPageId: 201,
  }
  const store = fakeStore([missingPage, validPage])
  const dirty = new Set(['missing-batch', 'valid-batch'])
  store.currentBatchId = 'missing-batch'
  store.batches = [
    { id: 'missing-batch', pages: [missingPage] },
    { id: 'valid-batch', pages: [validPage] },
  ]
  store.batchRenderPageFileIds = { 'missing-batch': [], 'valid-batch': [] }
  store.batchRenderOutputStale = { 'missing-batch': true, 'valid-batch': true }
  store.batchRenderLayoutKeys = { 'missing-batch': '', 'valid-batch': '' }
  store.isBatchUnsaved = (batchId) => dirty.has(batchId)
  store.acknowledgeBatchChanges = (_captured, _kinds, batchId) => dirty.delete(batchId)
  Object.defineProperty(store, 'hasUnsavedChanges', {
    get: () => dirty.size > 0,
  })
  const calls = []
  const persistence = createWorkspacePersistence({
    saveBatch: async (id) => {
      calls.push(id)
      if (id === 10) {
        return {
          data: null,
          error: Object.assign(new Error('Batch not found'), { status: 404 }),
        }
      }
      return { data: response(id, [validPage]), error: null }
    },
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  const result = await persistence.saveAllUnsavedBatches(store, { mode: 'discard' })

  assert.deepEqual(calls, [10, 20])
  assert.deepEqual(result, {
    savedBatchIds: ['valid-batch'],
    deferredDiscard: true,
  })
})

test('save-all retries once when an async write dirties the batch mid-save', async () => {
  // 自动转调的 debounce 落进 saveBatch 的 await 窗口：第 1 趟保存后批次仍脏，
  // 第 2 趟必须自动收敛，而不是取消关闭。
  const pages = [page(0)]
  const store = fakeStore(pages)
  let saveCount = 0
  // 第 1 趟保存结束时仍脏（转调在 await 窗口里落地），第 2 趟结束才干净。
  Object.defineProperty(store, 'hasUnsavedChanges', {
    get: () => saveCount < 2,
  })
  const persistence = createWorkspacePersistence({
    saveBatch: async (id) => {
      saveCount += 1
      return { data: response(id, pages), error: null }
    },
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await persistence.saveAllUnsavedBatches(store)

  assert.equal(saveCount, 2)
})

test('save-all gives up after a bounded number of passes', async () => {
  // 持续编辑不能让循环无界：仍然抛错，且请求次数有上限。
  const pages = [page(0)]
  const store = fakeStore(pages)
  store.hasUnsavedChanges = true
  let saveCount = 0
  const persistence = createWorkspacePersistence({
    saveBatch: async (id) => {
      saveCount += 1
      return { data: response(id, pages), error: null }
    },
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await assert.rejects(
    persistence.saveAllUnsavedBatches(store, { mode: 'discard' }),
    /New edits were made while saving/,
  )
  assert.equal(saveCount, 3)
})

test('new batch save binds returned history IDs and the allocated name', async () => {
  const pages = [page(0, null), page(1, null)]
  const store = fakeStore(pages)
  let createCount = 0
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => {
      createCount += 1
      return { data: { ...response(20, pages), display_name: 'Score (2)' }, error: null }
    },
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await persistence.saveBatch(store, 'local-batch')

  assert.equal(createCount, 1)
  assert.equal(store.patches.length, 2)
  assert.deepEqual(store.patches[1][1], {
    historyPageId: 101,
    historyBatchId: 20,
    batchLabel: 'Score (2)',
    jianpuText: '1 |',
    textAnchorBaselineText: 'baseline-1',
    textAnchorBaselineAnchors: pages[1].textAnchorBaselineAnchors,
  })
})

test('a score save response leaves a newer batch rename in place', async () => {
  const draft = { ...page(0), manualJianpu: true, batchLabel: 'Before rename' }
  const store = fakeStore([draft])
  store.patchPageById = (_, patch) => Object.assign(draft, patch)
  let finishSave
  const pending = new Promise((resolve) => { finishSave = resolve })
  const persistence = createWorkspacePersistence({
    saveBatch: () => pending,
    create: async () => assert.fail('create must not be called'),
  })

  const saving = persistence.saveBatch(store, draft.batchId)
  draft.batchLabel = 'After rename (2)'
  finishSave({ data: { ...response(10, [draft]), display_name: 'Before rename' }, error: null })
  await saving
  assert.equal(draft.batchLabel, 'After rename (2)')
})

test('render-state persistence acknowledges OCR and layout changes', async () => {
  const pages = [page(0)]
  const store = fakeStore(pages)
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async (id, request) => ({
      data: { ...response(id, pages), ...request },
      error: null,
    }),
  })

  await persistence.saveRenderState(store, 'local-batch', {
    renderPageFileIds: ['render-1'],
    renderPageOcrTexts: [{ page_index: 0, ocr_text: 'ocr' }],
    renderOutputStale: false,
    renderLayoutKey: 'layout',
    renderLayoutOverride: null,
  })

  assert.deepEqual(store.acknowledgements[0], [
    { jianpu: 1, ocr: 2, attachments: 3, layout: 4 },
    ['ocr', 'layout'],
    'local-batch',
  ])
})

test('a render history response cannot restore SVGs invalidated by a newer edit', async () => {
  const pages = [page(0)]
  const store = fakeStore(pages)
  const renderedFiles = ['render-1']
  store.batchRenderPageFileIds['local-batch'] = renderedFiles
  store.setBatchRenderPageFileIds = () => assert.fail('the source edit invalidated the render')
  const persistence = createWorkspacePersistence({
    saveBatch: async () => assert.fail('saveBatch must not be called'),
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async (id, request) => {
      // Editing the source clears the displayed render while history is saving it.
      store.batchRenderPageFileIds['local-batch'] = []
      return { data: { ...response(id, pages), ...request }, error: null }
    },
  })

  await persistence.saveRenderState(store, 'local-batch', {
    renderPageFileIds: renderedFiles,
    renderPageOcrTexts: [],
    renderOutputStale: false,
    renderLayoutKey: 'layout',
    renderLayoutOverride: null,
  })

  assert.deepEqual(store.batchRenderPageFileIds['local-batch'], [])
})

test('save response keeps an explicitly empty canonical anchor list', async () => {
  const pages = [page(0)]
  pages[0].textAnchorBaselineAnchors = [{
    source_id: 'stale-source',
    start_utf16: 0,
    end_utf16: 1,
    role: 'note',
    valid: true,
  }]
  const store = fakeStore(pages)
  const persistence = createWorkspacePersistence({
    saveBatch: async (id) => {
      const saved = response(id, pages)
      saved.pages[0].text_anchor_baseline_text = 'canonical-without-mappings'
      saved.pages[0].text_anchor_baseline_anchors = []
      return { data: saved, error: null }
    },
    create: async () => assert.fail('create must not be called'),
    updateRenderState: async () => assert.fail('render-state must not be called'),
  })

  await persistence.saveBatch(store, 'local-batch')

  assert.deepEqual(store.patches[0][1].textAnchorBaselineAnchors, [])
})

for (const kind of ['ocr', 'jianpu', 'attachments', 'layout', 'files']) {
  test(`recognition save cannot replace a newer ${kind} edit`, async () => {
    const pages = [page(0)]
    const store = fakeStore(pages)
    const edited = store.captureBatchChangeRevision()
    store.captureBatchChangeRevision = () => ({ ...edited })
    store.setBatchRenderPageFileIds = store.setBatchRenderPageOcrTexts =
      store.setBatchLayoutOverride = () => assert.fail('stale receipt')
    const persistence = createWorkspacePersistence({
      async saveBatch(id) {
        if (kind === 'files') store.batchRenderPageFileIds['local-batch'] = ['edited']
        else edited[kind]++
        return { data: response(id, pages), error: null }
      },
    })
    await persistence.saveBatch(store, 'local-batch')
    if (kind === 'jianpu' || kind === 'attachments') assert.deepEqual(store.patches, [])
    assert.deepEqual(store.acknowledgements[0][0], { jianpu: 1, ocr: 2, attachments: 3, layout: 4 })
  })
}
