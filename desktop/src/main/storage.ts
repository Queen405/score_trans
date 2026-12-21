/** 位置设置只记录用户意图。新目录由下一次启动的独立进程核验后一次切换。 */
import type { DirectoryChoice, DirectoryField, StoragePaths, StoragePathUpdate } from '../shared/ipc'
import { app } from 'electron'
import fs from 'node:fs'
import path from 'node:path'
import { randomUUID } from 'node:crypto'

const ELECTRON_USER_DATA_DIR = process.env.SCORE_TRANS_ELECTRON_USER_DATA_DIR || ''

type Locations = Omit<StoragePaths, 'configPath'>
export type StorageConfig = Locations & {
  configVersion?: number
  keep?: number
  restore?: string
  historyExpected?: boolean
  modes?: Record<string, string>
  pending?: Locations
  protectUploads?: boolean
}

export function configPath(): string {
  return path.join(app.getPath('userData'), 'storage-paths.json')
}

export function packagedRoot(): string {
  if (ELECTRON_USER_DATA_DIR && path.isAbsolute(ELECTRON_USER_DATA_DIR)) {
    return path.dirname(ELECTRON_USER_DATA_DIR)
  }
  const folder = process.platform === 'darwin'
    ? path.resolve(process.resourcesPath, '../../..', 'ScoreTrans')
    : path.dirname(app.getPath('exe'))
  return path.join(folder, 'UserData')
}

export function defaults() {
  const root = app.isPackaged ? packagedRoot() : path.join(app.getPath('home'), '.score_trans')
  return {
    dataDir: app.isPackaged ? path.join(root, 'data') : root,
    cacheDir: path.join(root, 'cache'),
    outputDir: path.join(root, 'exports'),
  }
}

export function readConfig(): StorageConfig {
  const file = configPath()
  if (!fs.existsSync(file)) {
    const { dataDir, cacheDir } = defaults()
    return { dataDir, cacheDir }
  }
  const config: StorageConfig = JSON.parse(fs.readFileSync(file, 'utf8'))
  for (const entry of [config, config.pending]) {
    if (entry && (!path.isAbsolute(entry.dataDir) || !path.isAbsolute(entry.cacheDir))) {
      throw new Error('Storage directories must be absolute')
    }
  }
  if (config.configVersion && config.configVersion !== 2) throw new Error('Unsupported storage configuration')
  return config
}

export function writeConfig(config: StorageConfig): void {
  const file = configPath()
  fs.mkdirSync(path.dirname(file), { recursive: true })
  const temp = file + '.' + randomUUID()
  try {
    fs.writeFileSync(temp, JSON.stringify(config, null, 2), 'utf8')
    fs.renameSync(temp, file)
  } finally {
    if (fs.existsSync(temp)) fs.unlinkSync(temp)
  }
}

/** 后端启动只读取核验成功的目录。即使清除待切换标记时磁盘已满，也不能打开未完成的目标。 */
export function protectUploads(): boolean {
  return readConfig().protectUploads === true
}

export function activeStoragePaths(): StoragePaths {
  const { dataDir, cacheDir } = readConfig()
  return { dataDir, cacheDir, configPath: configPath() }
}

export function loadStoragePaths(): StoragePaths {
  const config = readConfig()
  return config.pending ? { ...config.pending, configPath: configPath() } : activeStoragePaths()
}

export function configureElectronStoragePaths(): void {
  if (app.isPackaged) {
    const root = packagedRoot()
    for (const name of ['electron', 'downloads', 'logs', 'temp', 'exports', 'data', 'cache']) {
      const dir = path.join(root, name)
      fs.mkdirSync(dir, { recursive: true })
      fs.accessSync(dir, fs.constants.W_OK)
    }
    app.setPath('userData', path.join(root, 'electron'))
    app.setPath('temp', path.join(root, 'temp'))
    app.setPath('downloads', path.join(root, 'downloads'))
    app.setAppLogsPath(path.join(root, 'logs'))
    app.setPath('crashDumps', path.join(root, 'logs'))
  } else if (ELECTRON_USER_DATA_DIR) {
    if (!path.isAbsolute(ELECTRON_USER_DATA_DIR)) {
      throw new Error('SCORE_TRANS_ELECTRON_USER_DATA_DIR must be an absolute path')
    }
    fs.mkdirSync(ELECTRON_USER_DATA_DIR, { recursive: true })
    app.setPath('userData', ELECTRON_USER_DATA_DIR)
  }
  // 安装版的浏览器会话独立于谱面缓存，避免迁移时复制仍被 Chromium 锁定的文件。
  const sessionDir = path.join(app.isPackaged ? defaults().cacheDir : readConfig().cacheDir, 'electron-session')
  fs.mkdirSync(sessionDir, { recursive: true })
  app.setPath('sessionData', sessionDir)
}

function legacyCache(dataDir: string): string | undefined {
  const appData = app.getPath('appData')
  if (!appData) return
  const file = path.join(appData, 'score-trans-desktop', 'storage-paths.json')
  if (!fs.existsSync(file)) return
  try {
    const old: Locations = JSON.parse(fs.readFileSync(file, 'utf8'))
    if (!path.relative(dataDir, old.dataDir) && path.isAbsolute(old.cacheDir)) return old.cacheDir
  } catch {
    // A malformed preference must not prevent manual selection.
  }
  return undefined
}

function isFolder(dir: string) {
  return fs.existsSync(dir) && fs.lstatSync(dir).isDirectory()
}

export function pairedCache(dataDir: string): string | undefined {
  const candidates = [legacyCache(dataDir), path.join(dataDir, 'cache')]
  if (path.basename(dataDir).toLowerCase() === 'data') candidates.push(path.join(path.dirname(dataDir), 'cache'))
  return candidates.find(dir => dir && isFolder(dir) && isFolder(path.join(dir, 'uploads')))
}

function classify(field: 'dataDir' | 'cacheDir', dir: string): DirectoryChoice {
  const child = path.join(dir, field === 'dataDir' ? 'work' : 'uploads')
  if (isFolder(child)) {
    if (field === 'cacheDir') return { path: dir, mode: 'existing' }
    if (fs.existsSync(path.join(child, 'history.db'))) {
      return { path: dir, mode: 'existing', cacheDir: isFolder(path.join(dir, 'originals')) ? undefined : pairedCache(dir) }
    }
  }
  const files = fs.existsSync(dir) ? fs.readdirSync(dir) : []
  const sessionOnly = field === 'cacheDir' && !path.relative(dir, defaults().cacheDir)
    && files.every(name => name === 'electron-session')
  return { path: dir, mode: !files.length || sessionOnly ? 'copy' : 'invalid' }
}

export function inspectStoragePath(field: DirectoryField, directory: string | null): DirectoryChoice {
  if (!['dataDir', 'cacheDir', 'outputDir'].includes(field)) throw new Error('Invalid directory field')
  const raw = directory === null ? defaults()[field] : directory
  if (typeof raw !== 'string' || !path.isAbsolute(raw)) throw new Error('Expected an absolute path')
  const dir = path.resolve(raw)
  if (dir === path.parse(dir).root || (fs.existsSync(dir) && !isFolder(dir))) return { path: dir, mode: 'invalid' }
  if (app.isPackaged && (unsafeDirectory(dir) || (field !== 'cacheDir' && contains(defaults().cacheDir, dir)))) return { path: dir, mode: 'invalid' }
  if (field === 'outputDir' && contains(activeStoragePaths().cacheDir, dir)) return { path: dir, mode: 'invalid' }
  if (fs.existsSync(dir)) fs.accessSync(dir, fs.constants.W_OK)
  if (field === 'outputDir' || !path.relative(activeStoragePaths()[field], dir)) return { path: dir, mode: 'active' }
  return classify(field, dir)
}

export function contains(parent: string, child: string): boolean {
  const relative = path.relative(parent, child)
  return !path.isAbsolute(relative) && relative !== '..' && !relative.startsWith('..' + path.sep)
}

export function unsafeDirectory(dir: string): boolean {
  const root = packagedRoot()
  const reserved = ['engines', 'downloads/engines', 'temp', 'electron', 'logs'].map(name => path.join(root, name))
  reserved.push(path.join(path.dirname(root), 'resources'), path.join(path.dirname(root), 'locales'))
  for (let cursor = dir; path.dirname(cursor) !== cursor; cursor = path.dirname(cursor)) {
    if (path.basename(cursor).toLowerCase() === 'scoretrans-components'
      || (path.basename(cursor) === 'backups' && fs.existsSync(path.join(path.dirname(cursor), 'work')))
      || fs.existsSync(path.join(cursor, 'manifest.json')) && /^\d{14}-[a-f0-9]{32}$/.test(path.basename(cursor))) return true
    if (fs.existsSync(cursor) && fs.lstatSync(cursor).isSymbolicLink()) return true
  }
  const cache = defaults().cacheDir
  for (const name of ['pipeline', 'render-navigation', 'audiveris', 'electron-session', 'uploads']) {
    if (contains(path.join(cache, name), dir)) return true
  }
  return reserved.some(folder => contains(folder, dir) || contains(dir, folder))
}

export function saveStoragePaths(update: StoragePathUpdate): StoragePaths {
  const config = readConfig()
  if (config.restore) throw new Error('Restore pending')
  const { dataDir, cacheDir, pending } = config
  const current = pending ?? { dataDir, cacheDir }
  const next: Locations = { dataDir, cacheDir }
  for (const field of ['dataDir', 'cacheDir'] as const) {
    const flag = field === 'dataDir' ? 'useData' : 'useCache'
    const choice = inspectStoragePath(field, update[field] ?? current[field])
    const reuse = update[field] === undefined ? current[flag] : update[flag]
    if (choice.mode === 'invalid' || (choice.mode === 'existing') !== (reuse === true)) {
      throw new Error('目录内容已变化，请重新选择 / Select the directory again')
    }
    next[field] = choice.path
    if (reuse) next[flag] = true
  }
  if (!path.relative(next.dataDir, next.cacheDir)) throw new Error('数据和缓存请使用不同目录 / Use separate folders')
  if (contains(next.cacheDir, next.dataDir) || ['work', 'originals', 'backups'].some(key => contains(path.join(next.dataDir, key), next.cacheDir))) {
    throw new Error('数据目录不能放入缓存，缓存不能放入数据库目录 / Invalid nested paths')
  }
  const changed = path.relative(dataDir, next.dataDir) || path.relative(cacheDir, next.cacheDir)
  writeConfig({ ...config, pending: changed ? next : undefined })
  return { ...next, configPath: configPath() }
}

/** 复制失败时撤销待切换标记，让应用继续使用原库，允许用户选其他位置重试。 */
export async function applyPendingStorage(run: (file: string) => Promise<void>): Promise<void> {
  const config = readConfig()
  if (!config.pending) return
  try {
    await run(configPath())
  } catch (error) {
    const actual = readConfig()
    if (actual.pending && JSON.stringify(actual) === JSON.stringify(config)) {
      writeConfig({ ...config, pending: undefined })
    }
    throw error
  }
}
