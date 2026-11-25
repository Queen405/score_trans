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

function harness(t) {
  t.mock.timers.enable({ apis: ['setTimeout'] })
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
    await Promise.resolve()
    await Promise.resolve()
  }
  return { preview, calls, update, respond, tick: () => t.mock.timers.tick(200) }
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

test('debounces changes and only renders the latest complete request snapshot', async (t) => {
  const { preview, calls, update, respond, tick } = harness(t)
  update(88)
  update(90)
  tick()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].request.jianpu_content_scale_percent, 90)
  await respond(0, success('svg-90'))
  assert.equal(preview.response.value.svg_file_id, 'svg-90')
  assert.equal(preview.successfulRequest.value.jianpu_content_scale_percent, 90)
  assert.equal(preview.loading.value, false)
})

test('keeps the last valid response during loading and failure', async (t) => {
  const { preview, update, respond, tick } = harness(t)
  update(88)
  tick()
  await respond(0, success('svg-88'))
  update(92)
  tick()
  assert.equal(preview.response.value.svg_file_id, 'svg-88')
  await respond(1, failure('invalid layout'))
  assert.equal(preview.response.value.svg_file_id, 'svg-88')
  assert.equal(preview.successfulRequest.value.jianpu_content_scale_percent, 88)
  assert.equal(preview.error.value, 'invalid layout')
})

test('aborts stale work and late responses cannot replace a newer preview', async (t) => {
  const { preview, calls, update, respond, tick } = harness(t)
  update(88)
  tick()
  update(90)
  assert.equal(calls[0].signal.aborted, true)
  tick()
  await respond(1, success('svg-90'))
  await respond(0, success('svg-88'))
  assert.equal(preview.response.value.svg_file_id, 'svg-90')
  assert.equal(preview.successfulRequest.value.jianpu_content_scale_percent, 90)
})

for (const action of ['cancel', 'switch', 'disable']) {
  test(`${action} clears transient state and prevents stale resurrection`, async (t) => {
    const { preview, calls, update, respond, tick } = harness(t)
    update(88)
    tick()
    await respond(0, success('svg-88'))
    update(90)
    tick()
    if (action === 'cancel') {
      preview.invalidate()
      preview.clear()
    }
    if (action === 'switch') update(90, 'batch-2')
    if (action === 'disable') update(90, 'batch-1', false)
    assert.equal(calls[1].signal.aborted, true)
    await respond(1, success('stale'))
    if (action === 'switch') {
      tick()
      await respond(2, success('batch-2'))
      assert.equal(preview.response.value.svg_file_id, 'batch-2')
    } else {
      assert.equal(preview.response.value, null)
      assert.equal(preview.successfulRequest.value, null)
    }
  })
}


test('accepts a reactive Vue request without leaking proxies into the render call', async (t) => {
  const { preview, calls, respond, tick } = harness(t)
  const request = reactive({
    pages: [{ jianpu_text: '1 2 |', text_attachments: [] }],
    jianpu_content_scale_percent: 84,
  })

  preview.update({ sessionId: 'reactive-batch', enabled: true, request })
  tick()

  assert.equal(calls.length, 1)
  assert.equal(calls[0].request.jianpu_content_scale_percent, 84)
  assert.equal(Object.isExtensible(calls[0].request), true)
  await respond(0, success('reactive-svg'))
  assert.equal(preview.response.value.svg_file_id, 'reactive-svg')
})
