import assert from 'node:assert/strict'
import test from 'node:test'
import { createRequire } from 'node:module'
import { createLoader } from './lib/load-source.mjs'

const require = createRequire(import.meta.url)

test('a late progress poll cannot undo installation in another view', async t => {
  const old = globalThis.window
  globalThis.window = { setInterval: () => 1, clearInterval() {} }
  t.after(() => { if (old === undefined) delete globalThis.window; else globalThis.window = old })
  let finish, reply
  const { useEngines } = createLoader({
    vue: { ...require('vue'), onMounted() {} },
    'naive-ui': { useDialog: () => ({}), useMessage: () => ({}) },
    '../i18n': { t: key => key },
    '../api/engines': {
      changeEngine: () => new Promise(resolve => { finish = resolve }),
      engineStatus: () => new Promise(resolve => { reply = resolve }),
    },
  })('composables/useEngines.ts')
  const manager = useEngines()
  const view = useEngines()
  const install = manager.run('audiveris', 'install')
  const poll = view.refresh()
  const installed = { busy: null, installed: { audiveris: '1.0' } }
  finish({ data: installed })
  assert.equal(await install, true)
  reply({ data: { busy: 'audiveris', progress: 90, installed: {} } })
  await poll
  assert.deepEqual(manager.state.value, installed)
})
