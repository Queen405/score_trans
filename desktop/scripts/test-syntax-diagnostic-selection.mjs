import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { createPinia } from 'pinia'
import ts from 'typescript'

const syntaxApi = 'data:text/javascript,export const syntaxApi = {}'
const source = readFileSync(new URL('../src/renderer/src/stores/syntaxDiagnostics.ts', import.meta.url), 'utf8')
const compiled = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
}).outputText
  .replace("from 'vue'", "from '" + import.meta.resolve('vue') + "'")
  .replace("from 'pinia'", "from '" + import.meta.resolve('pinia') + "'")
  .replace("from '../api/syntax'", "from '" + syntaxApi + "'")
const { useSyntaxDiagnosticsStore } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'))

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
