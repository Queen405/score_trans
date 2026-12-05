import assert from 'node:assert/strict'
import test from 'node:test'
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

const source = compile('composables/useLiveJianpuDocument.ts')
  .replace("from 'vue'", `from '${import.meta.resolve('vue')}'`)
  .replace("import { renderApi } from '../api/render';", 'const renderApi = {};')
  .replace("'../utils/asyncCoordination'", JSON.stringify(moduleUrl(compile('utils/asyncCoordination.ts'))))
  .replace("'../utils/renderAbort'", JSON.stringify(moduleUrl(compile('utils/renderAbort.ts'))))
  .replace("from '../i18n'", `from '${i18nStubUrl}'`)
const { useLiveJianpuDocument } = await import(moduleUrl(source))

function harness(t) {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const calls = []
  const preview = useLiveJianpuDocument(
    (request, signal) => new Promise((resolve) => calls.push({ request, signal, resolve })),
  )
  t.after(() => preview.dispose())
  function update(text, documentId = 'a', enabled = true) {
    preview.update({
      documentId,
      enabled,
      request: { jianpu_text: text },
    })
  }
  async function respond(index, value) {
    calls[index].resolve(value)
    await Promise.resolve()
    await Promise.resolve()
  }
  return { preview, calls, update, respond, tick: () => t.mock.timers.tick(160) }
}

const success = (text) => ({
  data: { segments: [], jianpu_text: text },
  error: null,
})

test('loads a document after the debounce and replaces the previous one', async (t) => {
  const { preview, calls, update, tick, respond } = harness(t)

  update('first')
  assert.equal(preview.loading.value, true)
  tick()
  assert.equal(calls.length, 1)
  await respond(0, success('first'))
  assert.equal(preview.document.value.jianpu_text, 'first')
  assert.equal(preview.loading.value, false)

  update('second')
  tick()
  await respond(1, success('second'))
  assert.equal(preview.document.value.jianpu_text, 'second')
})

test('keeps only the latest debounced snapshot', async (t) => {
  const { calls, update, tick, respond } = harness(t)

  update('first')
  update('second')
  tick()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].request.jianpu_text, 'second')
  await respond(0, success('second'))
})

test('switching documents clears state and aborts the in-flight request', async (t) => {
  const { preview, calls, update, tick, respond } = harness(t)

  update('first', 'a')
  tick()
  await respond(0, success('first'))
  update('pending', 'a')
  tick()
  update('other', 'b')
  assert.equal(preview.document.value, null)
  assert.equal(calls[1].signal.aborted, true)
  await respond(1, success('stale'))
  assert.equal(preview.document.value, null)
})

for (const action of ['clear', 'disable', 'dispose']) {
  test(`${action} prevents a stale response from resurrecting the document`, async (t) => {
    const { preview, calls, update, tick, respond } = harness(t)
    update('first')
    tick()
    await respond(0, success('first'))
    update('pending')
    tick()
    if (action === 'clear') update('')
    if (action === 'disable') update('pending', 'a', false)
    if (action === 'dispose') preview.dispose()
    assert.equal(preview.document.value, null)
    assert.equal(calls[1].signal.aborted, true)
    await respond(1, success('stale'))
    assert.equal(preview.document.value, null)
    assert.equal(preview.error.value, '')
  })
}

test('request errors are shown and aborts stay silent', async (t) => {
  const { preview, update, tick, respond } = harness(t)

  update('broken')
  tick()
  await respond(0, { data: null, error: { message: '渲染失败', code: 'render_error' } })
  assert.equal(preview.error.value, '渲染失败')
  assert.equal(preview.loading.value, false)

  update('again')
  tick()
  await respond(1, { data: null, error: { message: 'cancelled', code: 'aborted' } })
  assert.equal(preview.error.value, '')
  assert.equal(preview.document.value, null)
})
