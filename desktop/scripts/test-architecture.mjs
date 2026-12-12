import assert from 'node:assert/strict'
import test from 'node:test'
import { inspect } from '../../tools/checks/frontend.mjs'

const source = 'desktop/src/renderer/src/'
function rules(file, text) {
  return inspect(source + file, text).map(row => row.rule).filter(rule => rule.startsWith('TS-') || rule === 'PARSE')
}

test('thin client calls and caught network errors are valid', () => {
  assert.deepEqual(rules('api/pages.ts', `
    import type { Something } from '@/stores/state'
    export const pagesApi = {
      list(): Promise<ApiResult<string[]>> {
        return apiFetch('/pages')
      },
      async read(): Promise<ApiResult<void>> {
        try { throw new Error() } catch (err) { return apiFailure(err) }
      },
    }`), [])
})

test('requests cannot own presentation, application state, queues or raw network calls', () => {
  const issues = rules('api/pages.ts', `
    import { useWorkspace } from '@/stores/workspace'
    const queue = createKeyedAsyncQueue()
    export const pagesApi = {
      async run(): Promise<void> {
        document.createElement('a')
        useMessage()
        await fetch('/pages')
      }
    }`)
  for (const rule of ['TS-LAYER', 'TS-QUEUE', 'TS-DOM', 'TS-RESULT', 'TS-HTTP']) {
    assert.ok(issues.includes(rule), rule)
  }
})

test('unhandled throws fail even when a result type is declared', () => {
  assert.ok(rules('api/throw.ts', `
    export async function load(): Promise<ApiResult<string>> {
      throw Error('failure')
    }`).includes('TS-RESULT'))
})

test('raw values cannot cross the API contract through async wrappers', () => {
  for (const value of ['await requireData(req)', 'Promise.resolve(false)', '{ data: 42 }', '[]']) {
    assert.ok(rules('api/pages.ts', 'export async function run() { return ' + value + ' }')
      .includes('TS-RESULT'), value)
  }
})

test('Vue reports the actual script line and ignores markup and comments', () => {
  const problems = inspect(source + 'views/Test.vue', `<template><div>fetch()</div></template>
<script setup lang="ts">
// import fs from 'fs'
const fs = await import('node:fs')
</script>`)
  assert.deepEqual(problems.filter(r => r.rule === 'TS-NODE').map(r => r.line), [4])
  assert.ok(!problems.some(r => r.rule === 'TS-HTTP'))
})

test('runtime dependencies and malformed sources cannot slip through the scan', () => {
  assert.ok(rules('utils/x.ts', `import { useLog } from '../stores/log'`).includes('TS-LAYER'))
  assert.ok(rules('api/broken.ts', 'const foo = {').includes('PARSE'))
  assert.ok(rules('api/client.ts', 'new EventSource(url)').includes('TS-HTTP'))
  assert.deepEqual(rules('api/client.ts', 'fetch(url)'), [])
})

test('nested functions have separate complexity metrics', () => {
  const findings = inspect(source + 'utils/size.ts', `function outer() {
    function inner() { if (a && b) return 2 }
    return inner()
  }`)
  const scores = findings.filter(r => r.rule === 'COMPLEX')
  assert.deepEqual(scores.map(r => [r.symbol, r.value]), [['outer', 1], ['outer.inner', 3]])
})
