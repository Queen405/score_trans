import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { createLoader } from './lib/load-source.mjs'

function storage(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'storage-change-'))
  t.after(() => fs.rmSync(root, { recursive: true }))
  const app = { getPath: key => path.join(root, key) }
  const api = createLoader({ electron: { app } })('../../main/storage.ts')
  return { ...api, root }
}

test('storage changes only take effect after a successful restart snapshot', async t => {
  const s = storage(t)
  const active = s.loadStoragePaths()
  const next = s.saveStoragePaths({ dataDir: path.join(s.root, 'next') })
  assert.equal(JSON.parse(fs.readFileSync(next.configPath)).dataDir, active.dataDir)
  assert.equal(fs.existsSync(next.dataDir), false)
  assert.deepEqual(s.activeStoragePaths(), active)
  assert.deepEqual(s.loadStoragePaths(), next)
  await assert.rejects(s.applyPendingStorage(async () => { throw new Error('copy failed') }), /copy failed/)
  assert.deepEqual(s.loadStoragePaths(), active)
  s.saveStoragePaths(next)
  await s.applyPendingStorage(async file => {
    const pending = JSON.parse(fs.readFileSync(file)).pending
    fs.writeFileSync(file, JSON.stringify(pending))
  })
  assert.deepEqual(s.loadStoragePaths(), next)
  await s.applyPendingStorage(() => assert.fail('already applied'))
})

test('returning to the active path before restart cancels the move', async t => {
  const s = storage(t)
  const active = s.loadStoragePaths()
  s.saveStoragePaths({ cacheDir: path.join(s.root, 'cache') })
  s.saveStoragePaths(active)
  await s.applyPendingStorage(() => assert.fail('move canceled'))
})
