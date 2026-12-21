import { app, dialog } from 'electron'
import fs from 'node:fs'
import path from 'node:path'
import { randomUUID } from 'node:crypto'
import type { BackupAction, BackupList } from '../shared/ipc'
import { getLocale } from './locale'
import { applyPendingStorage, configPath, defaults, pairedCache, readConfig,
  unsafeDirectory, writeConfig, type StorageConfig } from './storage'

type Run = (action: string) => Promise<string>
const label = (zh: string, en: string) => getLocale() === 'zh-CN' ? zh : en
const history = (dir: string) => fs.existsSync(path.join(dir, 'work', 'history.db'))
const isolated = !!process.env.SCORE_TRANS_ELECTRON_USER_DATA_DIR
let busy = false

function entries(directory: string): BackupList['entries'] {
  if (!fs.existsSync(directory)) return []
  const result: BackupList['entries'] = []
  for (const id of fs.readdirSync(directory)) {
    if (!/^\d{14}-[a-f0-9]{32}$/.test(id)) continue
    const root = path.join(directory, id)
    const manifest = path.join(root, 'manifest.json')
    if (!fs.existsSync(manifest) || fs.lstatSync(root).isSymbolicLink()) continue
    try {
      if (fs.lstatSync(manifest).isSymbolicLink()) continue
      const info = JSON.parse(fs.readFileSync(manifest, 'utf8'))
      if (info?.id !== id || typeof info.created !== 'string' || !Number.isFinite(info.bytes)) continue
      const { created, count, kind, version, bytes } = info
      result.push({ id, created, count, kind, version, bytes })
    } catch {
      console.warn('[backup] Unreadable manifest', id)
    }
  }
  return result.sort((a, b) => b.created.localeCompare(a.created))
}

export async function backupAction(run: Run, action: BackupAction, value?: string): Promise<BackupList> {
  if (busy) throw new Error('Backup in progress')
  const config = readConfig()
  const directory = path.join(config.dataDir, 'backups')
  if (action !== 'list' && config.pending) throw new Error(label('请先重启完成目录切换', 'Restart to finish changing folders'))
  if (action === 'manual') {
    busy = true
    try { await run('manual') } finally { busy = false }
  }
  const list = entries(directory)
  if (action === 'restore') {
    if (!value || !list.some(item => item.id === value)) throw new Error('Invalid backup')
    config.restore = value
    writeConfig(config)
  } else if (action === 'cancel') {
    delete config.restore
    writeConfig(config)
  } else if (action === 'keep') {
    if (!['3', '5', '10', '20'].includes(value ?? '')) throw new Error('Invalid retention')
    config.keep = Number(value)
    writeConfig(config)
  }
  return { directory, keep: config.keep ?? 5, entries: list, pending: config.restore }
}

function locationFile(): string {
  const parent = isolated ? app.getPath('userData') : path.join(app.getPath('appData'), 'ScoreTrans')
  return path.join(parent, 'storage-location.json')
}

async function discover(): Promise<void> {
  if (fs.existsSync(configPath())) return
  const file = locationFile()
  const current = defaults()
  if (!fs.existsSync(file)) return
  const previous = JSON.parse(fs.readFileSync(file, 'utf8'))
  if (!path.isAbsolute(previous.dataDir) || !path.isAbsolute(previous.cacheDir)) throw new Error('Invalid location')
  const same = previous.instance === configPath()
  if (!same && history(current.dataDir)) return
  const choice = await dialog.showMessageBox({
    type: 'question', message: label('找到以前的数据目录', 'Previous data folder found'),
    detail: previous.dataDir, buttons: [label('继续使用', 'Use existing'), label('退出', 'Exit'),
      ...(same ? [] : [label('新建独立资料库', 'Start a separate library')])], cancelId: 1,
  })
  if (choice.response === 1) throw new Error('Canceled')
  if (choice.response === 0) writeConfig({ dataDir: previous.dataDir, cacheDir: previous.cacheDir, historyExpected: true })
}

function validate(config: StorageConfig): void {
  if (path.resolve(config.dataDir) === path.resolve(config.cacheDir)) throw new Error('Data and cache overlap')
  const paths = [config.dataDir, config.cacheDir]
  if (config.pending) paths.push(config.pending.dataDir, config.pending.cacheDir)
  for (const dir of paths) {
    if (app.isPackaged && unsafeDirectory(dir)) throw new Error(label('目录与程序清理范围冲突 ', 'Unsafe path ') + dir)
  }
  for (const dir of [config.dataDir, config.cacheDir]) {
    if (!fs.existsSync(dir) && !config.configVersion && (isolated || !app.isPackaged)) {
      fs.mkdirSync(dir, { recursive: true })
    }
    fs.accessSync(dir, fs.constants.W_OK)
  }
}

async function check(run: Run): Promise<void> {
  const config = readConfig()
  const local = defaults()
  if (config.modes?.dataDir === 'default' && config.dataDir !== local.dataDir && history(local.dataDir)) {
    config.dataDir = local.dataDir
    if (config.modes.cacheDir === 'default') config.cacheDir = local.cacheDir
    validate(config)
    writeConfig(config)
  }
  validate(config)
  if (!config.configVersion && config.dataDir !== defaults().dataDir && !isolated
      && !history(config.dataDir) && !fs.existsSync(path.join(config.dataDir, '.upgrade.json'))) {
    throw new Error(label('自定义数据目录缺少历史库 ', 'Missing history in ') + config.dataDir)
  }
  if (!fs.existsSync(configPath())) writeConfig(config)
  const { missing } = JSON.parse(await run('check'))
  if (missing) dialog.showErrorBox(label('部分原谱缺失', 'Missing originals'), String(missing))
  const current = defaults()
  const { dataDir, cacheDir } = config
  const modes = { dataDir: dataDir === current.dataDir ? 'default' : 'custom',
    cacheDir: cacheDir === current.cacheDir ? 'default' : 'custom' }
  writeConfig({ ...config, modes, configVersion: 2, historyExpected: history(dataDir), restore: undefined })
}

async function recover(error: unknown): Promise<boolean> {
  const choice = await dialog.showMessageBox({
    type: 'error', message: label('无法安全打开用户数据', 'Cannot safely open your library'),
    detail: String(error), cancelId: 3, buttons: [label('重新检测', 'Retry'), label('选择已有数据目录', 'Open existing library'),
      label('恢复备份', 'Restore backup'), label('退出', 'Exit')],
  })
  if (choice.response === 3) return false
  if (choice.response === 0) {
    try {
      const config = readConfig()
      if (config.restore) writeConfig({ ...config, restore: undefined })
    } catch { /* Retry after the user repairs a malformed configuration. */ }
    return true
  }
  const selection = await dialog.showOpenDialog({ properties: ['openDirectory'] })
  if (selection.canceled) return true
  const selected = selection.filePaths[0]
  if (choice.response === 2) {
    const config = readConfig()
    if (path.dirname(selected) !== path.join(config.dataDir, 'backups')) throw new Error('Invalid backup location')
    const id = path.basename(selected)
    if (!entries(path.dirname(selected)).some(item => item.id === id)) throw new Error('Invalid backup')
    writeConfig({ ...config, restore: id, pending: undefined })
  } else {
    if (!history(selected) || unsafeDirectory(selected)) throw new Error('Missing work/history.db')
    if (fs.existsSync(configPath())) fs.copyFileSync(configPath(), configPath() + '.' + randomUUID())
    writeConfig({ dataDir: selected, cacheDir: pairedCache(selected) ?? defaults().cacheDir, historyExpected: true })
  }
  return true
}

export async function prepareStorage(run: Run): Promise<void> {
  for (;;) {
    try {
      await discover()
      await check(run)
      const before = readConfig()
      if (before.pending) {
        try {
          await applyPendingStorage(async () => { await run('switch') })
          await check(run)
        } catch (error) {
          writeConfig({ ...before, pending: undefined })
          dialog.showErrorBox(label('切换未完成，继续使用原目录', 'Switch failed, using previous folders'), String(error))
          await check(run)
        }
      }
      const { dataDir, cacheDir } = readConfig()
      const file = locationFile()
      fs.mkdirSync(path.dirname(file), { recursive: true })
      const temp = file + '.' + randomUUID()
      fs.writeFileSync(temp, JSON.stringify({ dataDir, cacheDir, version: app.getVersion(), instance: configPath() }))
      fs.renameSync(temp, file)
      return
    } catch (error) {
      if (!await recover(error)) throw error
    }
  }
}
