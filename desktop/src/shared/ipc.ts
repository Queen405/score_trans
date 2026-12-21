/**
 * 主进程和预加载脚本共享的通道约定。只有预加载脚本可以发起请求。
 * 这里只定义参数与返回值，主进程仍需校验来自窗口的路径、数据与关闭决定。
 */
export type CloseIntent = 'close' | 'relaunch'
export type CloseDecision = 'cancel' | 'proceed'

export interface CloseRequest {
  requestId: number
  intent: CloseIntent
}

export interface BackendConnection {
  baseURL: string
  token: string
}

export interface UpdateCheckResult {
  hasUpdate: boolean
  currentVersion: string
  latestVersion: string | null
  downloadUrl: string | null
  notes: string | null
  error: string | null
}

export type DirectoryField = 'dataDir' | 'cacheDir' | 'outputDir'

export interface DirectoryChoice {
  path: string
  mode: 'copy' | 'existing' | 'active' | 'invalid'
  cacheDir?: string
}

interface StorageModes {
  useData?: boolean
  useCache?: boolean
}

export interface StoragePaths extends StorageModes {
  dataDir: string
  cacheDir: string
  configPath: string
}

export interface StoragePathUpdate extends StorageModes {
  dataDir?: string
  cacheDir?: string
}

export interface BackupList {
  directory: string
  keep: number
  pending?: string
  entries: { id: string; version: string; created: string; count: number; kind: string; bytes: number }[]
}

export type BackupAction = 'list' | 'manual' | 'restore' | 'keep' | 'cancel'

interface Commands {
  'storage:backup': (action: BackupAction, value?: string) => BackupList
  'get-backend-connection': () => BackendConnection
  'window:minimize': () => void
  'window:toggle-maximize': () => boolean
  'window:is-maximized': () => boolean
  'app:request-close': (intent: CloseIntent) => void
  'app:close-listener-ready': () => void
  'dialog:select-directory': () => string | null
  'dialog:select-audiveris': () => string | null
  'storage:inspect': (field: DirectoryField, directory: string | null) => DirectoryChoice
  'storage:get': () => StoragePaths
  'storage:set': (paths: StoragePathUpdate) => StoragePaths
  'cache:clear-electron': () => void
  'app:check-update': () => UpdateCheckResult
  'app:get-version': () => string
  'app:open-external': (url: string) => void
  'file:save-export': (source: { buffer: ArrayBuffer }, dir: string, filename: string) => string
  'file:open-folder': (dir: string) => void
  'locale:get': () => string
  'locale:set': (locale: string) => string
}

interface Notifications {
  'window:maximized-changed': boolean
  'app:close-requested': CloseRequest
}

type Channel = keyof Commands
type Listener<K extends keyof Notifications> = (event: unknown, value: Notifications[K]) => void
type Resolution = [requestId: number, decision: CloseDecision]

export interface AppIpcMain {
  handle<K extends Channel>(
    channel: K,
    handler: (event: unknown, ...args: Parameters<Commands[K]>) =>
      ReturnType<Commands[K]> | Promise<ReturnType<Commands[K]>>,
  ): void
  removeHandler(channel: Channel): void
  on(channel: 'app:resolve-close', listener: (event: unknown, ...args: Resolution) => void): void
  removeAllListeners(channel: 'app:resolve-close'): void
}

export interface AppIpcRenderer {
  invoke<K extends Channel>(channel: K, ...args: Parameters<Commands[K]>): Promise<ReturnType<Commands[K]>>
  send(channel: 'app:resolve-close', ...args: Resolution): void
  on<K extends keyof Notifications>(channel: K, listener: Listener<K>): void
  removeListener<K extends keyof Notifications>(channel: K, listener: Listener<K>): void
}

export interface WindowEvents {
  send<K extends keyof Notifications>(channel: K, value: Notifications[K]): void
}
