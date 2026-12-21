import assert from 'node:assert/strict'
import test from 'node:test'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'
import { createLoader } from './lib/load-source.mjs'

const { buildBatchPersistenceSnapshot } = createLoader()('utils/historySavePayload.ts')

function page(index, historyBatchId = 10) {
  return {
    id: `local-${index}`,
    batchId: 'local-batch',
    historyPageId: historyBatchId ? 100 + index : null,
    historyBatchId,
    taskId: `task-${index}`,
    inputFileName: `page-${index}.png`,
    inputFileId: `input-${index}`,
    sourceDocumentFileId: 'source-pdf',
    sourceDocumentName: 'score.pdf',
    sourcePageIndex: index,
    sourceRotation: 90,
    musicxmlFileId: `xml-${index}`,
    jianpuText: `old-${index}`,
    ocrText: `ocr-${index}`,
    textAttachments: [{ id: `attachment-${index}`, text: `text-${index}`, role: 'title', anchor: { kind: 'page', page_index: index } }],
    svgFileId: `svg-${index}`,
    overlayFileId: `overlay-${index}`,
    sourceMapFileId: `map-${index}`,
    textHash: `hash-${index}`,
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
    errorMessage: [],
    omrFileId: `omr-${index}`,
    originalMusicxml: `<original-${index}/>` ,
    workingMusicxml: `<working-${index}/>` ,
    deletedSourceIds: [`deleted-${index}`],
  }
}

const batchText = '// @page 1 name="page-0.png"\nnew-0\n// @page 2 name="page-1.png"\nnew-1'

test('existing batch payload saves every page including non-current attachments', () => {
  const renderLayoutOverride = makeLayoutConfig({ jianpu_title_size_percent: 125 })
  const snapshot = buildBatchPersistenceSnapshot({
    pages: [page(0), { ...page(1), originalMusicxml: '', workingMusicxml: '' }],
    jianpuText: batchText,
    renderPageFileIds: ['render-1'],
    renderPageOcrTexts: [{ page_index: 0, ocr_text: 'render-ocr' }],
    renderOutputStale: false,
    renderLayoutKey: 'layout',
    renderLayoutOverride,
    source: 'save',
  })

  assert.equal(snapshot.kind, 'update')
  assert.equal(snapshot.historyBatchId, 10)
  assert.equal(snapshot.request.pages[1].jianpu_text, 'new-1')
  const [loaded, unloaded] = JSON.parse(JSON.stringify(snapshot.request)).pages
  assert.equal(loaded.original_musicxml, '<original-0/>')
  assert.equal(loaded.working_musicxml, '<working-0/>')
  assert.equal('original_musicxml' in unloaded, false)
  assert.equal('working_musicxml' in unloaded, false)
  assert.equal(snapshot.request.pages[1].text_attachments[0].id, 'attachment-1')
  assert.equal(snapshot.request.pages[1].text_anchor_baseline_text, 'baseline-1')
  assert.equal(
    snapshot.request.pages[1].text_anchor_baseline_anchors[0].source_id,
    'source-1',
  )
  assert.equal(snapshot.request.render_output_stale, false)
  assert.equal(snapshot.request.render_layout_override.jianpu_title_size_percent, 125)
  assert.notEqual(snapshot.request.render_layout_override, renderLayoutOverride)
})

test('saving rejected recognition clears pending IDs and keeps the current score and render', () => {
  const input = {
    pages: [page(0), page(1)],
    jianpuText: batchText,
    renderPageFileIds: ['render-1'],
    renderPageOcrTexts: [],
    renderOutputStale: false,
    renderLayoutKey: 'layout',
    renderLayoutOverride: null,
    source: 'save',
  }
  const pending = buildBatchPersistenceSnapshot({ ...input, pendingPageIds: new Set(['local-1']) })
  assert.deepEqual(pending.request.pending_jianpu_page_ids, [101])
  assert.equal(pending.request.pages[1].jianpu_text, 'old-1')

  const rejected = buildBatchPersistenceSnapshot({ ...input, pendingPageIds: new Set() })
  assert.deepEqual(rejected.request.pending_jianpu_page_ids, [])
  assert.equal(rejected.request.jianpu_text, batchText)
  assert.equal(rejected.request.pages[1].jianpu_text, 'new-1')
  assert.deepEqual(rejected.request.render_page_file_ids, ['render-1'])
  assert.equal(rejected.request.render_output_stale, false)
})

test('new batch payload creates all page and render state in one request', () => {
  const snapshot = buildBatchPersistenceSnapshot({
    pages: [page(0, null), page(1, null)],
    jianpuText: batchText,
    renderPageFileIds: [],
    renderPageOcrTexts: [],
    renderOutputStale: false,
    renderLayoutKey: '',
    renderLayoutOverride: null,
    source: 'save',
  })

  assert.equal(snapshot.kind, 'create')
  assert.equal(snapshot.request.pages.length, 2)
  assert.equal(snapshot.request.pages[0].jianpu_text, 'new-0')
  assert.equal(snapshot.request.pages[1].text_attachments[0].text, 'text-1')
  assert.equal(snapshot.request.pages[0].text_anchor_baseline_text, 'baseline-0')
  assert.equal(snapshot.request.pages[1].source_document_file_id, 'source-pdf')
  assert.equal(snapshot.request.pages[1].source_document_name, 'score.pdf')
  assert.equal(snapshot.request.pages[1].source_page_index, 1)
  assert.equal(snapshot.request.pages[1].source_rotation, 90)
  assert.equal(snapshot.request.render_output_stale, true)
  assert.equal(snapshot.request.render_layout_override, null)
})

test('mixed or incomplete history identity is rejected before saving', () => {
  const mixed = [page(0), page(1)]
  mixed[1].historyPageId = null

  assert.throws(
    () => buildBatchPersistenceSnapshot({
      pages: mixed,
      jianpuText: batchText,
      renderPageFileIds: [],
      renderPageOcrTexts: [],
      renderOutputStale: true,
      renderLayoutKey: '',
      source: 'save',
    }),
    /history identity/,
  )
})


test('200 页批次新建和更新时分别只扫描一次整谱', () => {
  const { parseJianpuPageSections } = createLoader()('utils/jianpuPageSections.ts')
  let scans = 0
  const load = createLoader({
    './jianpuPageSections': {
      parseJianpuPageSections(text) {
        scans++
        return parseJianpuPageSections(text)
      },
    },
  })
  const { buildBatchPersistenceSnapshot } = load('utils/historySavePayload.ts')
  const bodies = Array.from({ length: 200 }, (_, i) => '1 2 3 4 | // ' + (i + 1))
  const jianpuText = bodies.map((text, i) => '// @page ' + (i + 1) + '\n' + text).join('\n')
  for (const id of [null, 10]) {
    scans = 0
    const snapshot = buildBatchPersistenceSnapshot({
      pages: bodies.map((_, i) => page(i, id)),
      jianpuText,
      renderPageFileIds: [],
      renderPageOcrTexts: [],
      renderOutputStale: true,
      renderLayoutKey: '',
      renderLayoutOverride: null,
      source: 'save',
    })
    assert.equal(scans, 1)
    assert.deepEqual(snapshot.request.pages.map(item => item.jianpu_text), bodies)
  }
})
