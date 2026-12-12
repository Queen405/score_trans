import assert from 'node:assert/strict'
import test from 'node:test'
import { EventEmitter } from 'node:events'
import { createLoader } from './lib/load-source.mjs'

test('preload exposes only the application API and detaches listeners', async () => {
  const ipcRenderer = new EventEmitter()
  const exposed = {}
  const calls = []
  ipcRenderer.invoke = async (...args) => { calls.push(args) }
  const load = createLoader({
    electron: {
      ipcRenderer,
      contextBridge: { exposeInMainWorld: (name, value) => { exposed[name] = value } },
    },
  })
  load('../../preload/index.ts')
  assert.deepEqual(Object.keys(exposed), ['api'])
  const { api } = exposed
  const events = []
  const detach = api.onCloseRequested(request => events.push(request))
  const request = { intent: 'relaunch', requestId: 7 }
  ipcRenderer.emit('app:close-requested', {}, request)
  detach()
  ipcRenderer.emit('app:close-requested', {}, request)
  assert.deepEqual(events, [request])
  await api.relaunchApp()
  await api.setStoragePaths({ cacheDir: 'test' })
  assert.deepEqual(calls, [['app:request-close', 'relaunch'], ['storage:set', { cacheDir: 'test' }]])
})

test('a rejected settings update restores the previously pending location', async t => {
  const oldWindow = globalThis.window
  t.after(() => { globalThis.window = oldWindow })
  const writes = []
  const previous = { dataDir: 'planned', cacheDir: 'cache' }
  globalThis.window = {
    api: {
      getStoragePaths: async () => previous,
      setStoragePaths: async paths => {
        if (paths.dataDir === 'blocked') throw new Error('storage failed')
        writes.push(paths)
        return paths
      },
    },
  }
  const load = createLoader({ '../api/client': {}, '../api/settings': {} })
  const store = load('stores/settingsStorage.ts').useSettingsStorage()
  store.activeDataDir.value = 'current'
  store.activeCacheDir.value = 'cache'
  await store.loadStoragePaths()
  assert.equal(store.storageRestartRequired.value, true)
  let calls = 0
  const reject = async () => { calls++; throw new Error('settings failed') }
  await assert.rejects(store.saveWithStorage('blocked', 'cache', reject), /storage failed/)
  assert.equal(calls, 0)
  await assert.rejects(store.saveWithStorage('next', 'cache', reject), /settings failed/)
  assert.equal(calls, 1)
  assert.deepEqual(writes, [{ dataDir: 'next', cacheDir: 'cache' }, previous])
  assert.equal(store.dataDir.value, 'planned')
  await store.saveWithStorage('current', 'cache', async () => 'ok')
  assert.equal(store.storageRestartRequired.value, false)
})
