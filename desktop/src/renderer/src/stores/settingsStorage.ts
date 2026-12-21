import { computed, ref } from 'vue'
import { requireData } from '../api/client'
import { settingsApi } from '../api/settings'
import type { CacheCleanupResponse } from '../models/types'
import type { StoragePaths } from '../../../shared/ipc'
import { normalizePath } from './settingsDraft'

/** 主进程保存下次启动的位置。正在使用的目录由后端返回，重启前二者可能不同。 */
export function useSettingsStorage() {
  const existing = { dataDir: new Set<string>(), cacheDir: new Set<string>() }
  function rememberDirectory(field: keyof typeof existing, path: string, reuse: boolean) {
    if (reuse) existing[field].add(path)
    else existing[field].delete(path)
  }

  function selection(dataDir: string, cacheDir: string) {
    return {
      dataDir, cacheDir,
      ...(existing.dataDir.has(dataDir) ? { useData: true } : {}),
      ...(existing.cacheDir.has(cacheDir) ? { useCache: true } : {}),
    }
  }

  const dataDir = ref('')
  const cacheDir = ref('')
  const activeDataDir = ref('')
  const activeCacheDir = ref('')
  const storageConfigPath = ref('')
  const storageRestartRequired = computed(() =>
    normalizePath(dataDir.value) !== normalizePath(activeDataDir.value)
    || normalizePath(cacheDir.value) !== normalizePath(activeCacheDir.value),
  )

  function relaunchApp(): Promise<void> {
    return window.api.relaunchApp()
  }

  function applyPaths(paths: StoragePaths): void {
    rememberDirectory('dataDir', paths.dataDir, !!paths.useData)
    rememberDirectory('cacheDir', paths.cacheDir, !!paths.useCache)
    dataDir.value = paths.dataDir
    cacheDir.value = paths.cacheDir
    storageConfigPath.value = paths.configPath
  }

  async function loadStoragePaths(): Promise<void> {
    applyPaths(await window.api.getStoragePaths())
  }

  /**
   * 目录写入失败时不提交后端设置。后端拒绝请求时撤销刚登记的切换，
   * 即使用户此前已选择过待重启目录，也恢复到这一轮编辑之前的值。
   */
  async function saveWithStorage<T>(data: string, cache: string, save: () => Promise<T>): Promise<T> {
    if (data === dataDir.value && cache === cacheDir.value) return save()
    const previous = selection(dataDir.value, cacheDir.value)
    const pending = await window.api.setStoragePaths(selection(data, cache))
    try {
      const result = await save()
      applyPaths(pending)
      return result
    } catch (error) {
      await window.api.setStoragePaths(previous)
      throw error
    }
  }

  return {
    dataDir, cacheDir, activeDataDir, activeCacheDir, storageConfigPath, storageRestartRequired,
    ...useCacheManagement(), rememberDirectory, relaunchApp, loadStoragePaths, saveWithStorage,
  }
}

function useCacheManagement() {
  const cacheSizeBytes = ref(0)
  const cacheSizeAvailable = ref(false)
  const cacheSizeLoading = ref(false)
  const cacheSizeError = ref(false)
  let cacheSizeRequest: Promise<void> | null = null
  let cacheSizeGeneration = 0
  function loadCacheSize(): Promise<void> {
    if (cacheSizeRequest) return cacheSizeRequest
    const generation = cacheSizeGeneration
    cacheSizeLoading.value = true
    cacheSizeError.value = false
    cacheSizeRequest = (async () => {
      try {
        const result = await requireData(settingsApi.cacheSize())
        if (generation !== cacheSizeGeneration) return
        cacheSizeBytes.value = result.cache_size_bytes
        cacheSizeAvailable.value = true
      } catch {
        if (generation === cacheSizeGeneration) cacheSizeError.value = true
      } finally {
        cacheSizeLoading.value = false
        cacheSizeRequest = null
      }
    })()
    return cacheSizeRequest
  }

  async function clearCache(): Promise<CacheCleanupResponse> {
    cacheSizeGeneration++
    const result = await requireData(settingsApi.clearCache())
    cacheSizeGeneration++
    cacheSizeBytes.value = result.after_bytes
    cacheSizeAvailable.value = true
    cacheSizeError.value = false
    await window.api.clearElectronCache()
    return result
  }

  return { cacheSizeBytes, cacheSizeAvailable, cacheSizeLoading, cacheSizeError, loadCacheSize, clearCache }
}
