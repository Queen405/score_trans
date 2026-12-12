import { app } from 'electron'
import { t } from './locale'

export interface UpdateCheckResult {
  hasUpdate: boolean
  currentVersion: string
  latestVersion: string | null
  downloadUrl: string | null
  notes: string | null
  error: string | null
}

interface Manifest {
  version: string
  url: string
  /** macOS 使用独立的 arm64 安装包。 */
  urlMac?: string
  notes?: string
}

const UPDATE_MANIFEST_URL =
  process.env.SCORE_TRANS_UPDATE_MANIFEST_URL ??
  'https://score-trans-1320022301.cos.ap-beijing.myqcloud.com/download/latest.json'

const FETCH_TIMEOUT_MS = 15000

export async function checkForUpdate(): Promise<UpdateCheckResult> {
  const currentVersion = app.getVersion()
  const base: UpdateCheckResult = {
    hasUpdate: false,
    currentVersion,
    latestVersion: null,
    downloadUrl: null,
    notes: null,
    error: null,
  }

  let response: Response
  try {
    response = await fetch(`${UPDATE_MANIFEST_URL}?t=${Date.now()}`, {
      headers: { 'Cache-Control': 'no-cache' },
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    })
  } catch (err) {
    return { ...base, error: t('update.connectFailed', { error: errorMessage(err) }) }
  }

  if (!response.ok) {
    return { ...base, error: t('update.badStatus', { status: response.status }) }
  }

  let manifest: unknown
  try {
    manifest = await response.json()
  } catch (err) {
    return { ...base, error: t('update.badFormat', { error: errorMessage(err) }) }
  }

  return resolveUpdate(manifest, currentVersion, process.platform)
}

/** 只接受三段数字版本和当前平台的安装包。缺少对应文件时不显示可下载状态。 */
export function resolveUpdate(input: unknown, currentVersion: string, platform: string): UpdateCheckResult {
  const invalid = {
    hasUpdate: false, currentVersion, latestVersion: null,
    downloadUrl: null, notes: null, error: t('update.missingFields'),
  }
  if (!input || typeof input !== 'object') return invalid
  const manifest = input as Partial<Manifest>
  const remote = manifest.version
  const format = /^\d+\.\d+\.\d+$/
  if (typeof remote !== 'string' || !format.test(remote) || !format.test(currentVersion)) return invalid
  const downloadUrl = platform === 'darwin' ? manifest.urlMac : platform === 'win32' ? manifest.url : null
  if (!downloadUrl || typeof downloadUrl !== 'string') return invalid
  try {
    const url = new URL(downloadUrl)
    if (!['http:', 'https:'].includes(url.protocol)
      || !url.pathname.toLowerCase().endsWith(platform === 'darwin' ? '.dmg' : '.exe')) return invalid
  } catch {
    return invalid
  }
  const local = currentVersion.split('.').map(BigInt)
  const parts = remote.split('.').map(BigInt)
  const first = parts.findIndex((part, i) => part !== local[i])
  return {
    hasUpdate: first >= 0 && parts[first]! > local[first]!,
    currentVersion, latestVersion: remote, downloadUrl,
    notes: typeof manifest.notes === 'string' ? manifest.notes : null,
    error: null,
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
