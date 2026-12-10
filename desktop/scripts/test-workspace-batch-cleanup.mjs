import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'
import ts from 'typescript'
import { createPinia, setActivePinia } from 'pinia'
import { i18nStubUrl } from './lib/i18n-stub.mjs'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))

function compileModule(sourcePath, replacements = []) {
  let compiled = ts.transpileModule(fs.readFileSync(sourcePath, 'utf8'), {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
    fileName: sourcePath,
  }).outputText
  for (const [from, to] of replacements) {
    compiled = compiled.replaceAll(from, to)
  }
  return `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
}

const jianpuSectionsPath = path.resolve(
  here,
  '../src/renderer/src/utils/jianpuPageSections.ts',
)
const jianpuSyntaxPath = path.resolve(
  here,
  '../src/renderer/src/utils/jianpuSyntax.ts',
)
const jianpuSyntaxUrl = compileModule(jianpuSyntaxPath)
const jianpuSectionsUrl = compileModule(jianpuSectionsPath, [
  ["from './jianpuSyntax'", `from '${jianpuSyntaxUrl}'`],
])
const unsavedChangeStatePath = path.resolve(
  here,
  '../src/renderer/src/utils/unsavedChangeState.ts',
)
const unsavedChangeStateUrl = compileModule(unsavedChangeStatePath)
const liveRecognitionStateUrl = compileModule(path.resolve(
  here,
  '../src/renderer/src/utils/liveRecognitionState.ts',
))
const workspacePath = path.resolve(
  here,
  '../src/renderer/src/stores/workspace.ts',
)
const jianpuLayoutUrl = compileModule(path.resolve(
  here,
  '../src/renderer/src/utils/jianpuLayout.ts',
))
const workspaceUrl = compileModule(workspacePath, [
  ["from 'pinia'", `from '${pathToFileURL(path.resolve(here, '../node_modules/pinia/dist/pinia.mjs')).href}'`],
  ["from 'vue'", `from '${pathToFileURL(path.resolve(here, '../node_modules/vue/dist/vue.runtime.esm-bundler.js')).href}'`],
  ["from '../utils/jianpuPageSections'", `from '${jianpuSectionsUrl}'`],
  ["from '../utils/liveRecognitionState'", `from '${liveRecognitionStateUrl}'`],
  ["from '../utils/unsavedChangeState'", `from '${unsavedChangeStateUrl}'`],
  ["from '../utils/jianpuLayout'", `from '${jianpuLayoutUrl}'`],
  ["from '../i18n'", `from '${i18nStubUrl}'`],
])
const { useWorkspaceStore } = await import(workspaceUrl)

function createLoadedBatch(pageCount = 3) {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()
  const pages = Array.from({ length: pageCount }, (_, index) => ({
    inputFileName: `page-${index + 1}.png`,
    inputFileId: `input-${index + 1}`,
    jianpuText: `${index + 1} |`,
  }))
  store.loadBatch(
    pages,
    0,
    pages.map((_, index) => `svg-${index + 1}`),
    '',
    pages.map((_, index) => ({ page_index: index, ocr_text: `ocr-${index + 1}` })),
    false,
    '67:92:90',
    makeLayoutConfig({ jianpu_content_scale_percent: 82 }),
  )
  for (let index = 0; index < pageCount; index += 1) {
    store.setBatchRenderPageOcrText(index, `dirty-${index + 1}`, index !== 1)
  }
  store.setBatchJianpuText(''.padEnd(0), true)
  return store
}

test('a provisional history load can restore the previous selection and other batches', () => {
  const store = createLoadedBatch(2)
  const previousBatchId = store.currentBatchId
  store.acknowledgeBatchChanges(store.captureBatchChangeRevision(), undefined, previousBatchId)
  store.selectPage(1)
  const previousPageId = store.currentPage.id
  store.startManualJianpu('', 'Other draft')
  const otherBatchId = store.currentBatchId
  store.selectBatch(previousBatchId)
  store.selectPageById(previousPageId)

  const retained = store.loadBatch(
    [{ inputFileName: 'opened.png', inputFileId: 'opened', jianpuText: '1 |' }],
    0, [], '', [], false, '', null, [], { retainPreviousBatches: true },
  )
  const openedBatchId = store.currentBatchId
  assert.deepEqual(retained, [previousBatchId, otherBatchId])

  store.selectBatch(previousBatchId)
  store.selectPageById(previousPageId)
  store.releaseInactiveBatches([openedBatchId])
  assert.equal(store.currentPage.id, previousPageId)
  assert.deepEqual(store.batches.map((batch) => batch.id), [previousBatchId, otherBatchId])
})

test('new blank Jianpu stays clean and discarding it leaves the previous batch available', () => {
  const store = createLoadedBatch(1)
  const previousBatchId = store.currentBatchId
  store.acknowledgeBatchChanges(store.captureBatchChangeRevision(), undefined, previousBatchId)
  const previousPage = store.currentPage

  store.startManualJianpu('', 'Untitled Jianpu')
  const draftBatchId = store.currentBatchId
  assert.notEqual(draftBatchId, previousBatchId)
  assert.equal(store.currentPage.manualJianpu, true)
  assert.equal(store.currentPage.historyBatchId, null)
  assert.equal(store.currentBatchJianpuText, '')
  assert.equal(store.hasUnsavedChanges, false)

  store.setBatchJianpuText('1 2 3 4 |')
  assert.equal(store.currentBatchHasUnsavedChanges, true)
  store.discardCurrentBatch()
  assert.equal(store.batchJianpuTexts[draftBatchId], undefined)
  assert.deepEqual(store.pages, [previousPage])
  assert.equal(store.hasUnsavedChanges, false)

  store.startManualJianpu('', 'Untitled Jianpu')
  assert.notEqual(store.currentBatchId, draftBatchId)
  assert.equal(store.currentBatchJianpuText, '')
  assert.equal(store.currentBatchHasUnsavedChanges, false)
})

test('removing a middle page reindexes batch OCR state and removes only that page data', () => {
  const store = createLoadedBatch(3)
  const batchId = store.currentBatchId
  const removedId = store.pages[1].id
  store.markBatchJianpuPagePending(removedId)

  store.removePage(1)

  assert.deepEqual(store.currentBatchRenderPageFileIds, ['svg-1', 'svg-3'])
  assert.equal(store.currentBatchRenderLayoutKey, '67:92:90')
  assert.deepEqual(store.batchRenderPageOcrTextsFor(batchId), [
    { page_index: 0, ocr_text: 'dirty-1' },
    { page_index: 1, ocr_text: 'dirty-3' },
  ])
  assert.deepEqual(store.batchRenderPageOcrDirty[batchId], { 0: true, 1: true })
  assert.equal(store.currentBatchRenderPageOcrDirty, true)
  assert.deepEqual(store.currentBatchJianpuPendingPageIds, [])
  assert.equal(store.pages.length, 2)
})

test('removing the last page preserves earlier batch OCR state without stale numeric keys', () => {
  const store = createLoadedBatch(3)
  const batchId = store.currentBatchId

  store.removePage(2)

  assert.deepEqual(store.currentBatchRenderPageFileIds, ['svg-1', 'svg-2'])
  assert.deepEqual(store.batchRenderPageOcrTextsFor(batchId), [
    { page_index: 0, ocr_text: 'dirty-1' },
    { page_index: 1, ocr_text: 'dirty-2' },
  ])
  assert.deepEqual(
    Object.keys(store.batchRenderPageOcrTexts[batchId] ?? {}).map(Number),
    [0, 1],
  )
  assert.deepEqual(store.batchRenderPageOcrDirty[batchId], { 0: true, 1: false })
})

test('removing the final batch page deletes every per-batch record', () => {
  const store = createLoadedBatch(1)
  const batchId = store.currentBatchId
  store.markBatchJianpuPagePending(store.pages[0].id)

  store.removePage(0)

  assert.equal(store.pages.length, 0)
  assert.equal(store.currentBatchId, null)
  assert.equal(store.batchRenderPageFileIds[batchId], undefined)
  assert.equal(store.batchRenderPageOcrTexts[batchId], undefined)
  assert.equal(store.batchRenderPageOcrDirty[batchId], undefined)
  assert.equal(store.batchRenderLayoutKeys[batchId], undefined)
  assert.equal(store.batchLayoutOverrides[batchId], undefined)
  assert.equal(store.batchJianpuTexts[batchId], undefined)
  assert.equal(store.batchJianpuDirty[batchId], undefined)
  assert.equal(store.batchJianpuPendingPageIds[batchId], undefined)
  assert.equal(store.batchUserChangeRevisions[batchId], undefined)
})

test('render stale state alone does not count as an unsaved user edit', () => {
  const store = createLoadedBatch(1)
  const batchId = store.currentBatchId
  const captured = store.captureBatchChangeRevision(batchId)
  store.acknowledgeBatchChanges(captured, undefined, batchId)

  store.setBatchRenderPageOcrTexts(
    [{ page_index: 0, ocr_text: 'persisted' }],
    true,
    batchId,
  )

  assert.equal(store.currentBatchRenderOutputStale, true)
  assert.equal(store.currentBatchHasUnsavedChanges, false)
  assert.equal(store.hasUnsavedChanges, false)
})

test('store acknowledges only captured edits and keeps a later edit dirty', () => {
  const store = createLoadedBatch(1)
  const batchId = store.currentBatchId
  store.acknowledgeBatchChanges(
    store.captureBatchChangeRevision(batchId),
    undefined,
    batchId,
  )
  store.markBatchAttachmentUserEdited(batchId)
  const captured = store.captureBatchChangeRevision(batchId)
  store.markBatchAttachmentUserEdited(batchId)

  store.acknowledgeBatchChanges(captured, undefined, batchId)

  assert.equal(store.currentBatchAttachmentUserEdited, true)
  assert.equal(store.hasUnsavedChanges, true)
})

test('workspace load and replacement preserve independent text-anchor baselines', () => {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()
  const baselineAnchors = [{
    source_id: 's1:i1',
    start_utf16: 3,
    end_utf16: 4,
    role: 'note',
    valid: true,
  }]
  store.loadBatch([{
    inputFileName: 'page.png',
    inputFileId: 'input',
    jianpuText: '😀 1 |',
    textAnchorBaselineText: '😀 1 |',
    textAnchorBaselineAnchors: baselineAnchors,
  }], 0)

  baselineAnchors[0].start_utf16 = 99
  assert.equal(store.pages[0].textAnchorBaselineText, '😀 1 |')
  assert.equal(store.pages[0].textAnchorBaselineAnchors[0].start_utf16, 3)

  store.replacePage(0, [{
    inputFileName: 'replacement.png',
    inputFileId: 'replacement',
    jianpuText: '😀 2 |',
    textAnchorBaselineText: '😀 2 |',
    textAnchorBaselineAnchors: [{ ...baselineAnchors[0], start_utf16: 3 }],
  }])

  assert.equal(store.pages[0].textAnchorBaselineText, '😀 2 |')
  assert.equal(store.pages[0].textAnchorBaselineAnchors[0].start_utf16, 3)
})

test('unbound Jianpu edits are unsaved but have no persistable close target', () => {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()

  store.setBatchJianpuText('1 2 3 |', true)

  assert.equal(store.currentBatchId, null)
  assert.equal(store.hasUnsavedChanges, true)
  assert.equal(store.hasPersistableUnsavedChanges, false)
})

test('a new draft batch remains persistable on close', () => {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()
  store.addInputPage('draft.png', 'input-draft')

  store.setBatchJianpuText('1 2 3 |', true)

  assert.equal(store.hasUnsavedChanges, true)
  assert.equal(store.hasPersistableUnsavedChanges, true)
})

test('deleting the backing history makes only that local batch unpersistable', () => {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()
  store.loadBatch([{
    inputFileName: 'history.png',
    inputFileId: 'input-history',
    historyPageId: 100,
    historyBatchId: 10,
    jianpuText: '1 2 3 |',
  }], 0)
  store.setBatchJianpuText('1 2 4 |', true)

  assert.equal(store.hasPersistableUnsavedChanges, true)
  store.markHistoryBatchDeleted(10)

  assert.equal(store.hasUnsavedChanges, true)
  assert.equal(store.hasPersistableUnsavedChanges, false)
})

test('clearing history makes every loaded history batch unpersistable', () => {
  setActivePinia(createPinia())
  const store = useWorkspaceStore()
  store.loadBatch([{
    inputFileName: 'history.png',
    inputFileId: 'input-history',
    historyPageId: 100,
    historyBatchId: 10,
    jianpuText: '1 2 3 |',
  }], 0)
  store.setBatchJianpuText('1 2 4 |', true)

  store.markAllHistoryBatchesDeleted()

  assert.equal(store.hasUnsavedChanges, true)
  assert.equal(store.hasPersistableUnsavedChanges, false)
})


test('layout overrides are cloned, tracked as edits, and cleared explicitly', () => {
  const store = createLoadedBatch(1)
  const batchId = store.currentBatchId
  const override = makeLayoutConfig({ jianpu_title_size_percent: 135 })
  store.acknowledgeBatchChanges(
    store.captureBatchChangeRevision(batchId),
    undefined,
    batchId,
  )

  store.setBatchLayoutOverride(override, batchId)
  override.jianpu_title_size_percent = 90

  assert.equal(store.currentBatchLayoutOverride.jianpu_title_size_percent, 135)
  assert.equal(store.isBatchChangeKindUnsaved(batchId, 'layout'), true)
  store.acknowledgeBatchChanges(
    store.captureBatchChangeRevision(batchId),
    ['layout'],
    batchId,
  )
  assert.equal(store.currentBatchHasUnsavedChanges, false)

  store.setBatchLayoutOverride(null, batchId, false)
  assert.equal(store.currentBatchLayoutOverride, null)
})
