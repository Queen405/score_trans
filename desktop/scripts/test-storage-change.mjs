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

test('installed app keeps data and downloads under UserData across restarts', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'score-installed-'))
  t.after(() => fs.rmSync(root, { recursive: true }))
  const paths = { exe: path.join(root, 'Score Trans.exe') }
  const app = {
    isPackaged: true,
    getPath: key => paths[key],
    setPath: (key, value) => { paths[key] = value },
    setAppLogsPath: value => { paths.logs = value },
  }
  const s = createLoader({ electron: { app } })('../../main/storage.ts')
  if (process.platform === 'darwin' || process.env.SCORE_TRANS_ELECTRON_USER_DATA_DIR) return t.skip()
  s.configureElectronStoragePaths()
  const base = path.join(root, 'UserData')
  assert.equal(paths.downloads, path.join(base, 'downloads'))
  assert.equal(paths.sessionData, path.join(base, 'cache', 'electron-session'))
  assert.equal(s.saveStoragePaths({ dataDir: root }).dataDir, path.join(base, 'data'))
  const score = path.join(base, 'exports', 'score.xml')
  fs.writeFileSync(score, 'notes')
  s.configureElectronStoragePaths()
  assert.equal(fs.readFileSync(score, 'utf8'), 'notes')
})
