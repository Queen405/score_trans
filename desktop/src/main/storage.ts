/** 位置设置只记录用户意图。新目录由下一次启动的独立进程核验后一次切换。 */
import type { StoragePaths, StoragePathUpdate } from '../shared/ipc'
import { app } from 'electron'
import fs from 'node:fs'
import path from 'node:path'
import { randomUUID } from 'node:crypto'

const ELECTRON_USER_DATA_DIR = process.env.SCORE_TRANS_ELECTRON_USER_DATA_DIR || ''

type Locations = Omit<StoragePaths, 'configPath'>
type StorageConfig = Locations & { pending?: Locations }

function configPath(): string {
  return path.join(app.getPath('userData'), 'storage-paths.json')
}

function packagedRoot(): string {
  if (ELECTRON_USER_DATA_DIR && path.isAbsolute(ELECTRON_USER_DATA_DIR)) {
    return path.dirname(ELECTRON_USER_DATA_DIR)
  }
  const folder = process.platform === 'darwin'
    ? path.resolve(process.resourcesPath, '../../..', 'ScoreTrans')
    : path.dirname(app.getPath('exe'))
  return path.join(folder, 'UserData')
}

function readConfig(): StorageConfig {
  if (app.isPackaged) {
    const root = packagedRoot()
    return { dataDir: path.join(root, 'data'), cacheDir: path.join(root, 'cache') }
  }
  const file = configPath()
  if (!fs.existsSync(file)) {
    const dataDir = path.join(app.getPath('home'), '.score_trans')
    return { dataDir, cacheDir: path.join(dataDir, 'cache') }
  }
  const config: StorageConfig = JSON.parse(fs.readFileSync(file, 'utf8'))
  for (const entry of [config, config.pending]) {
    if (entry && (!path.isAbsolute(entry.dataDir) || !path.isAbsolute(entry.cacheDir))) {
      throw new Error('Storage directories must be absolute')
    }
  }
  return config
}

function writeConfig(config: StorageConfig): void {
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
export function activeStoragePaths(): StoragePaths {
  const { dataDir, cacheDir } = readConfig()
  return { dataDir, cacheDir, configPath: configPath() }
}

export function loadStoragePaths(): StoragePaths {
  const config = readConfig()
  const { dataDir, cacheDir } = config.pending ?? config
  return { dataDir, cacheDir, configPath: configPath() }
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
  // Chromium 会话只跟随已生效的配置。目录切换失败时原会话仍可用。
  const sessionDir = path.join(readConfig().cacheDir, 'electron-session')
  fs.mkdirSync(sessionDir, { recursive: true })
  app.setPath('sessionData', sessionDir)
}

export function saveStoragePaths(update: StoragePathUpdate): StoragePaths {
  if (app.isPackaged) return activeStoragePaths()
  const { dataDir, cacheDir, pending } = readConfig()
  const current = pending ?? { dataDir, cacheDir }
  const next = {
    dataDir: path.resolve(update.dataDir?.trim() || current.dataDir),
    cacheDir: path.resolve(update.cacheDir?.trim() || current.cacheDir),
  }
  const changed = path.relative(dataDir, next.dataDir) || path.relative(cacheDir, next.cacheDir)
  writeConfig({ dataDir, cacheDir, pending: changed ? next : undefined })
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
      writeConfig({ dataDir: config.dataDir, cacheDir: config.cacheDir })
    }
    throw error
  }
}
