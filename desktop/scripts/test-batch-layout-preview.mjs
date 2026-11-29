import assert from 'node:assert/strict'
import test from 'node:test'
import { reactive } from 'vue'
import fs from 'node:fs'
import ts from 'typescript'
import { fileURLToPath } from 'node:url'
import { i18nStubUrl } from './lib/i18n-stub.mjs'

function compile(relative) {
  const file = fileURLToPath(new URL(`../src/renderer/src/${relative}`, import.meta.url))
  return ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
    fileName: file,
  }).outputText
}
function moduleUrl(code) {
  return `data:text/javascript;base64,${Buffer.from(code).toString('base64')}`
}
const source = compile('composables/useBatchLayoutPreview.ts')
  .replace("from 'vue'", `from '${import.meta.resolve('vue')}'`)
  .replace("import { renderApi } from '../api/render';", 'const renderApi = {};')
  .replace("'../utils/asyncCoordination'", JSON.stringify(moduleUrl(compile('utils/asyncCoordination.ts'))))
  .replace("'../utils/renderAbort'", JSON.stringify(moduleUrl(compile('utils/renderAbort.ts'))))
  .replace("from '../i18n'", `from '${i18nStubUrl}'`)
const { useBatchLayoutPreview } = await import(moduleUrl(source))
const { disabledRhythmGaps, layoutPreviewEffect, readLayoutPagePreview } = await import(
  moduleUrl(compile('utils/layoutPreview.ts'))
)

test('preview identifies unaffected controls and changes on other pages', () => {
  const page = (drawing, features = []) => ({ drawing, features, marginY: 1700, footerY: 1720 })
  const before = [page('first'), page('second', ['voices'])]
  assert.deepEqual(layoutPreviewEffect('jianpu_voice_gap_percent', 0, before, before), {
    kind: 'inapplicable', feature: 'voices',
  })
  const after = [page('first'), page('changed', ['voices'])]
  assert.deepEqual(layoutPreviewEffect('jianpu_voice_gap_percent', 0, after, before), {
    kind: 'other-pages', pages: [2],
  })
  assert.equal(layoutPreviewEffect('jianpu_voice_gap_percent', 1, after, before), null)
  assert.deepEqual(layoutPreviewEffect('jianpu_footer_protection_mm', 0, [page('first')], before), {
    kind: 'page-count', count: 1,
  })
})

test('preview distinguishes moved page limits from an unchanged drawing', () => {
  const metadata = {
    'data-layout-drawing': 'fixed-drawing',
    'data-layout-margin-y': '1700',
    'data-layout-footer-y': '1680',
    'data-layout-features': 'systems parts',
  }
  const read = () => readLayoutPagePreview({ getAttribute: (key) => metadata[key] ?? null })
  const before = read()
  metadata['data-layout-footer-y'] = '1600'
  const after = read()
  assert.equal(after.footerY, 1600)
  assert.deepEqual(after.features, ['systems', 'parts'])
  assert.deepEqual(layoutPreviewEffect('jianpu_footer_protection_mm', 0, [after], [before]), {
    kind: 'unchanged',
  })
  delete metadata['data-layout-features']
  assert.equal(read(), null, 'missing metadata is not an empty list of rhythmic features')
})

test('disables a rhythm gap only when all preview pages confirm it is inapplicable', () => {
  const page = (features = []) => ({ drawing: 'drawing', features, marginY: 1700, footerY: 1720 })
  const short = 'jianpu_short_note_gap_percent'
  const beat = 'jianpu_beat_gap_percent'
  assert.deepEqual(disabledRhythmGaps([], 0), [])
  assert.deepEqual(disabledRhythmGaps([page()], 2), [])
  assert.deepEqual(disabledRhythmGaps([page(), null], 2), [])
  assert.deepEqual(disabledRhythmGaps([page(), page()], 2), [short, beat])
  assert.deepEqual(disabledRhythmGaps([page(), page(['short-notes'])], 2), [beat])
  assert.deepEqual(disabledRhythmGaps([page(), page(['short-notes', 'beat-gaps'])], 2), [])
})

function harness(t) {
  const calls = []
  const preview = useBatchLayoutPreview((request, signal) => new Promise((resolve) => {
    calls.push({ request, signal, resolve })
  }))
  t.after(() => preview.dispose())
  const request = (scale) => ({
    pages: [{ jianpu_text: '1 2 |' }],
    jianpu_content_scale_percent: scale,
  })
  function update(scale = 88, sessionId = 'batch-1', enabled = true) {
    preview.update({ sessionId, enabled, request: request(scale) })
  }
  async function respond(index, value) {
    calls[index].resolve(value)
    await new Promise((resolve) => setImmediate(resolve))
  }
  return { preview, calls, update, respond }
}
const success = (id) => ({
  data: {
    svg_file_id: id,
    pages: [{ page_index: 0, svg_file_id: id, page_width: 1240, page_height: 1754 }],
    page_width: 1240,
    page_height: 1754,
  },
  error: null,
})
const failure = (message) => ({ data: null, error: { message, code: 'render' } })

test('starts immediately and coalesces continuous drag changes into the latest trailing frame', async (t) => {
  const { preview, calls, update, respond } = harness(t)
  update(88)
  assert.equal(calls.length, 1, 'the first drag frame must not wait for a debounce timer')
  update(89)
  update(90)
  update(91)
  assert.equal(calls.length, 1, 'only one request may be active')

  await respond(0, success('svg-88'))
  assert.equal(calls.length, 2)
  assert.equal(calls[1].request.jianpu_content_scale_percent, 91)
  assert.equal(preview.loading.value, true)
  await respond(1, success('svg-91'))
  assert.equal(preview.response.value.svg_file_id, 'svg-91')
  assert.equal(preview.successfulRequest.value.jianpu_content_scale_percent, 91)
  assert.equal(preview.loading.value, false)
})

test('shows completed frames during dragging instead of waiting for the final frame', async (t) => {
  const { preview, calls, update, respond } = harness(t)
  update(88)
  update(90)
  await respond(0, success('svg-88'))
  assert.equal(preview.response.value.svg_file_id, 'svg-88')
  assert.equal(calls[0].signal.aborted, false, 'dragging must not abort every intermediate frame')
  assert.equal(calls[1].request.jianpu_content_scale_percent, 90)
  await respond(1, success('svg-90'))
  assert.equal(preview.response.value.svg_file_id, 'svg-90')
})

test('keeps the last valid response during loading and failure', async (t) => {
  const { preview, update, respond } = harness(t)
  update(88)
  await respond(0, success('svg-88'))
  update(92)
  assert.equal(preview.response.value.svg_file_id, 'svg-88')
  await respond(1, failure('invalid layout'))
  assert.equal(preview.response.value.svg_file_id, 'svg-88')
  assert.equal(preview.successfulRequest.value.jianpu_content_scale_percent, 88)
  assert.equal(preview.error.value, 'invalid layout')
  assert.equal(preview.loading.value, false)
})

for (const action of ['cancel', 'switch', 'disable']) {
  test(`${action} clears transient state and prevents stale resurrection`, async (t) => {
    const { preview, calls, update, respond } = harness(t)
    update(88)
    await respond(0, success('svg-88'))
    update(90)
    if (action === 'cancel') {
      preview.invalidate()
      preview.clear()
    }
    if (action === 'switch') update(90, 'batch-2')
    if (action === 'disable') update(90, 'batch-1', false)
    assert.equal(calls[1].signal.aborted, true)
    await respond(1, success('stale'))
    if (action === 'switch') {
      await respond(2, success('batch-2'))
      assert.equal(preview.response.value.svg_file_id, 'batch-2')
    } else {
      assert.equal(preview.response.value, null)
      assert.equal(preview.successfulRequest.value, null)
    }
  })
}

test('accepts a reactive Vue request without leaking proxies into the render call', async (t) => {
  const { preview, calls, respond } = harness(t)
  const request = reactive({
    pages: [{ jianpu_text: '1 2 |', text_attachments: [] }],
    jianpu_content_scale_percent: 84,
  })

  preview.update({ sessionId: 'reactive-batch', enabled: true, request })
  assert.equal(calls.length, 1)
  assert.equal(calls[0].request.jianpu_content_scale_percent, 84)
  assert.equal(Object.isExtensible(calls[0].request), true)
  await respond(0, success('reactive-svg'))
  assert.equal(preview.response.value.svg_file_id, 'reactive-svg')
})
