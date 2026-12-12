import { createLoader } from './lib/load-source.mjs'
import assert from 'node:assert/strict'
import test from 'node:test'
import { apiClientUrl } from './lib/i18n-stub.mjs'

const apiClient = await import(apiClientUrl)

test('API wrappers return an error tuple instead of rejecting', async () => {
  const previousWindow = globalThis.window
  const previousFetch = globalThis.fetch
  let authorization = ''
  globalThis.window = {
    api: {
      getBackendConnection: async () => ({
        baseURL: 'http://test.invalid',
        token: 'process-local-test-token',
      }),
    },
  }
  globalThis.fetch = async (_input, options) => {
    authorization = new Headers(options?.headers).get('authorization') ?? ''
    throw new Error('network down')
  }

  try {
    await apiClient.initializeBackendConnection()
    const result = await apiClient.apiFetch('/health')

    assert.equal(result.data, null)
    assert.equal(result.error?.localized.detail, 'network down')
    assert.equal(authorization, 'Bearer process-local-test-token')
    await assert.rejects(apiClient.requireData(Promise.resolve(result)), error => error === result.error)
  } finally {
    globalThis.window = previousWindow
    globalThis.fetch = previousFetch
  }
})


test('JSON adapters preserve routes, payloads and cancellation without overriding multipart boundaries', async t => {
  const oldFetch = globalThis.fetch
  t.after(() => { globalThis.fetch = oldFetch })
  const requests = []
  globalThis.fetch = async (url, init) => {
    requests.push({ ...init, path: new URL(url).pathname })
    return new Response('{}')
  }
  const load = createLoader({ './client': apiClient })
  const signal = new AbortController().signal
  await load('api/render.ts').renderApi.batchA4({ pages: [] }, signal)
  await load('api/history.ts').historyApi.updatePage(18, { ocr_text: '' })
  await load('api/settings.ts').settingsApi.update({ jianpu_measure_duration_check: false })
  const form = new FormData()
  await apiClient.apiFetch('/files/upload', { method: 'POST', body: form })
  assert.deepEqual(requests.slice(0, 3).map(r => [r.method, r.path, JSON.parse(r.body)]), [
    ['POST', '/render/batch-a4', { pages: [] }],
    ['PATCH', '/history/pages/18', { ocr_text: '' }],
    ['PUT', '/settings', { jianpu_measure_duration_check: false }],
  ])
  assert.equal(requests[0].signal, signal)
  assert.ok(requests.slice(0, 3).every(r => r.headers.get('content-type') === 'application/json'))
  assert.equal(requests[3].headers.has('content-type'), false)
  assert.equal(requests[3].body, form)
})
