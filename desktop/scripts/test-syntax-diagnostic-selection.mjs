import assert from 'node:assert/strict'
import test from 'node:test'
import { createRequire } from 'node:module'
import { createLoader } from './lib/load-source.mjs'

const { createPinia } = createRequire(import.meta.url)('pinia')
const syntaxApi = {}
const { useSyntaxDiagnosticsStore } = createLoader({ '../api/syntax': { syntaxApi } })('stores/syntaxDiagnostics.ts')

function createValidation(t) {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const calls = []
  syntaxApi.validate = (req, signal) => new Promise(resolve => {
    calls.push({ text: req.jianpu_text, signal, resolve })
  })
  const store = useSyntaxDiagnosticsStore(createPinia())
  t.after(() => store.$dispose())
  return { store, calls }
}

function success(id) {
  return { data: { diagnostics: [{ id, severity: 'warning' }], lyrics: [] }, error: null }
}

test('重复调度和即时校验共用同一个请求，切批后即使正文相同也要重验', async t => {
  const { store, calls } = createValidation(t)
  store.schedule('A')
  t.mock.timers.tick(350)
  store.schedule('A')
  t.mock.timers.tick(50)
  const first = store.validate('A')
  store.schedule('A')
  t.mock.timers.tick(500)
  assert.equal(calls.length, 1)
  calls[0].resolve(success('first'))
  await first
  await store.validate('A')
  assert.equal(calls.length, 1)
  store.resetForDocument('A')
  const second = store.validate('A')
  assert.equal(calls.length, 2)
  calls[1].resolve(success('second'))
  await second
  assert.equal(store.diagnostics[0].id, 'second')
})

test('编辑立即取消过期请求，防抖期内的迟到结果不能覆盖新文档', async t => {
  const { store, calls } = createValidation(t)
  const pending = store.validate('A')
  store.schedule('B')
  store.schedule('C')
  assert.ok(calls[0].signal.aborted)
  calls[0].resolve(success('stale'))
  await pending
  assert.equal(store.validatedText, null)
  t.mock.timers.tick(400)
  assert.deepEqual(calls.map(c => c.text), ['A', 'C'])
  const last = store.validate('C')
  calls[1].resolve(success('current'))
  await last
  assert.equal(store.diagnostics[0].id, 'current')
})

test('失败的校验允许重试，销毁工作区后终止待处理的校验', async t => {
  const { store, calls } = createValidation(t)
  const first = store.validate('A')
  calls[0].resolve({ data: null, error: { code: 'failed', localized: { key: 'error' } } })
  await first
  const retry = store.validate('A')
  assert.equal(calls.length, 2)
  store.$dispose()
  assert.ok(calls[1].signal.aborted)
  calls[1].resolve(success('late'))
  await retry
  assert.equal(store.validatedText, null)
})

test('diagnostic highlighting expires without clearing the warning or navigating again', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const store = useSyntaxDiagnosticsStore(createPinia())
  store.diagnostics = [{ id: 'warning', severity: 'warning' }]
  store.setActive('warning')
  const version = store.selectionVersion
  t.mock.timers.tick(2999)
  assert.equal(store.activeId, 'warning')
  t.mock.timers.tick(1)
  assert.equal(store.activeId, null)
  assert.equal(store.warningCount, 1)
  assert.equal(store.selectionVersion, version)
  store.$dispose()
})

test('another click renews highlighting and clearing the store cancels it', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const store = useSyntaxDiagnosticsStore(createPinia())
  store.setActive('warning')
  t.mock.timers.tick(2000)
  store.setActive('warning')
  t.mock.timers.tick(2000)
  assert.equal(store.activeId, 'warning')
  store.clear()
  assert.equal(store.activeId, null)
  store.setActive('error')
  t.mock.timers.tick(1000)
  assert.equal(store.activeId, 'error')
  store.$dispose()
  assert.equal(store.activeId, null)
})
