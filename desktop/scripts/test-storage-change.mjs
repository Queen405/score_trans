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
  const dataDir = path.join(root, '用户数据')
  assert.equal(s.saveStoragePaths({ dataDir }).dataDir, dataDir)
  assert.equal(s.activeStoragePaths().dataDir, path.join(base, 'data'))
  assert.equal(s.inspectStoragePath('dataDir', null).path, path.join(base, 'data'))
  assert.equal(s.inspectStoragePath('outputDir', null).path, path.join(base, 'exports'))
  assert.equal(s.loadStoragePaths().dataDir, dataDir)
  const score = path.join(base, 'exports', 'score.xml')
  fs.writeFileSync(score, 'notes')
  s.configureElectronStoragePaths()
  assert.equal(fs.readFileSync(score, 'utf8'), 'notes')
})

test('an existing library requires explicit reuse and suggests its companion cache', t => {
  const s = storage(t)
  const dataDir = path.join(s.root, '旧版', 'data')
  const cacheDir = path.join(s.root, '旧版', 'cache')
  fs.mkdirSync(path.join(dataDir, 'work'), { recursive: true })
  fs.writeFileSync(path.join(dataDir, 'work', 'history.db'), 'fixture')
  fs.mkdirSync(path.join(cacheDir, 'uploads'), { recursive: true })
  assert.equal(s.inspectStoragePath('dataDir', dataDir).cacheDir, cacheDir)
  assert.throws(() => s.saveStoragePaths({ dataDir }))
  const next = s.saveStoragePaths({ dataDir, cacheDir, useData: true, useCache: true })
  assert.equal(next.useData, true)
  assert.equal(next.useCache, true)
  assert.equal(s.inspectStoragePath('dataDir', path.join(dataDir, 'work')).mode, 'invalid')
  assert.throws(() => s.saveStoragePaths({ dataDir: 'relative' }))
  assert.throws(() => s.saveStoragePaths({ dataDir: path.join(s.root, 'new'), useData: true }))
})

test('installed paths cannot enter application cleanup or backup trees', t => {
  if (process.platform === 'darwin' || process.env.SCORE_TRANS_ELECTRON_USER_DATA_DIR) return t.skip()
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'score-upgrade-')))
  t.after(() => fs.rmSync(root, { recursive: true }))
  const paths = { exe: path.join(root, 'Score Trans.exe') }
  const app = {
    isPackaged: true, getPath: key => paths[key],
    setPath: (key, value) => { paths[key] = value }, setAppLogsPath() {},
  }
  const s = createLoader({ electron: { app } })('../../main/storage.ts')
  s.configureElectronStoragePaths()
  for (const item of ['resources/store', 'UserData/engines/store', 'UserData/temp', 'UserData/downloads/engines', 'ScoreTrans-components/data', 'UserData/cache/pipeline/db']) {
    assert.equal(s.inspectStoragePath('dataDir', path.join(root, item)).mode, 'invalid')
  }
  const db = path.join(root, 'UserData/data/work')
  fs.mkdirSync(db)
  assert.equal(s.inspectStoragePath('dataDir', path.join(db, '../backups/example')).mode, 'invalid')
  assert.throws(() => s.saveStoragePaths({ cacheDir: path.join(root, 'UserData/data/originals') }))
})

test('backup actions require existing IDs and cannot race a pending switch', async t => {
  const s = storage(t)
  const p = createLoader({ './storage': s, './locale': { getLocale: () => 'en-US' }, electron: {} })('../../main/protection.ts')
  const run = () => assert.fail('unexpected command')
  assert.equal((await p.backupAction(run, 'keep', '10')).keep, 10)
  await assert.rejects(p.backupAction(run, 'keep', '0'))
  await assert.rejects(p.backupAction(run, 'restore', '../other'))
  s.saveStoragePaths({ dataDir: path.join(s.root, 'new') })
  await assert.rejects(p.backupAction(run, 'manual'), /Restart/)
})

test('a damaged manifest does not hide the other restore points', async t => {
  const s = storage(t)
  const p = createLoader({ './storage': s, './locale': { getLocale: () => 'en-US' }, electron: {} })('../../main/protection.ts')
  const directory = path.join(s.activeStoragePaths().dataDir, 'backups')
  const valid = '20261221100000-' + 'a'.repeat(32)
  for (const id of [valid, valid.replace(/a/g, 'b')]) {
    fs.mkdirSync(path.join(directory, id), { recursive: true })
    fs.writeFileSync(path.join(directory, id, 'manifest.json'), id === valid
      ? JSON.stringify({ id, created: '2026-12-21', bytes: 100 }) : '{')
  }
  const result = await p.backupAction(() => assert.fail(), 'list')
  assert.deepEqual(result.entries.map(item => item.id), [valid])
})
