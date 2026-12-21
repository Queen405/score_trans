// AGPL-3.0-or-later · Queen405 · See ADDITIONAL_TERMS.md in the repository root (§7b–c).
import { contextBridge, ipcRenderer as electronRenderer } from 'electron'
import type {
  BackupAction, AppIpcRenderer, DirectoryChoice, DirectoryField, BackendConnection, CloseDecision, CloseRequest, StoragePaths, StoragePathUpdate, UpdateCheckResult,
} from '../shared/ipc'

const ipcRenderer: AppIpcRenderer = electronRenderer

const api = {
  getBackendConnection: async (): Promise<BackendConnection> => {
    return ipcRenderer.invoke('get-backend-connection')
  },
  minimizeWindow: async (): Promise<void> => {
    await ipcRenderer.invoke('window:minimize')
  },
  toggleMaximizeWindow: async (): Promise<boolean> => {
    return ipcRenderer.invoke('window:toggle-maximize')
  },
  isMaximized: async (): Promise<boolean> => {
    return ipcRenderer.invoke('window:is-maximized')
  },
  closeWindow: async (): Promise<void> => {
    await ipcRenderer.invoke('app:request-close', 'close')
  },
  onCloseRequested: (callback: (request: CloseRequest) => void): (() => void) => {
    const listener = (_event: unknown, request: CloseRequest) => callback(request)
    ipcRenderer.on('app:close-requested', listener)
    return () => ipcRenderer.removeListener('app:close-requested', listener)
  },
  notifyCloseListenerReady: async (): Promise<void> => {
    await ipcRenderer.invoke('app:close-listener-ready')
  },
  resolveCloseRequest: (
    requestId: number,
    decision: CloseDecision,
  ): void => {
    ipcRenderer.send('app:resolve-close', requestId, decision)
  },
  onMaximizedChanged: (callback: (maximized: boolean) => void): (() => void) => {
    const listener = (_event: unknown, maximized: boolean) => {
      callback(maximized)
    }
    ipcRenderer.on('window:maximized-changed', listener)
    return () => {
      ipcRenderer.removeListener('window:maximized-changed', listener)
    }
  },
  selectDirectory: async (): Promise<string | null> => {
    return ipcRenderer.invoke('dialog:select-directory')
  },
  selectAudiveris: async (): Promise<string | null> => {
    return ipcRenderer.invoke('dialog:select-audiveris')
  },
  inspectStoragePath: (field: DirectoryField, directory: string | null): Promise<DirectoryChoice> =>
    ipcRenderer.invoke('storage:inspect', field, directory),
  backups: (action: BackupAction, value?: string) => ipcRenderer.invoke('storage:backup', action, value),
  getStoragePaths: async (): Promise<StoragePaths> => {
    return ipcRenderer.invoke('storage:get')
  },
  setStoragePaths: async (paths: StoragePathUpdate): Promise<StoragePaths> => {
    return ipcRenderer.invoke('storage:set', paths)
  },
  relaunchApp: async (): Promise<void> => {
    await ipcRenderer.invoke('app:request-close', 'relaunch')
  },
  clearElectronCache: async (): Promise<void> => {
    await ipcRenderer.invoke('cache:clear-electron')
  },
  checkForUpdate: async (): Promise<UpdateCheckResult> => {
    return ipcRenderer.invoke('app:check-update')
  },
  getVersion: async (): Promise<string> => {
    return ipcRenderer.invoke('app:get-version')
  },
  openExternal: async (url: string): Promise<void> => {
    await ipcRenderer.invoke('app:open-external', url)
  },
  saveExportFile: async (
    source: { buffer: ArrayBuffer },
    dir: string,
    filename: string,
  ): Promise<string> => {
    return ipcRenderer.invoke('file:save-export', source, dir, filename)
  },
  openFolder: async (dir: string): Promise<void> => {
    await ipcRenderer.invoke('file:open-folder', dir)
  },
  getLocale: async (): Promise<string> => {
    return await ipcRenderer.invoke('locale:get')
  },
  setLocale: async (locale: string): Promise<string> => {
    return await ipcRenderer.invoke('locale:set', locale)
  },
}

export type BackendAPI = typeof api

contextBridge.exposeInMainWorld('api', api)
