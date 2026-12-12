import type { UploadResponse } from '../models/types'
import { present } from '../i18n'
import { errorNotice, isLocalized, redactDetail, type LocalizedMessage } from '../i18n/notice'

type BackendConnection = Awaited<
  ReturnType<Window['api']['getBackendConnection']>
>

let backendConnection: BackendConnection | null = null

function fallbackBackendConnection(): BackendConnection {
  const viteEnv = import.meta.env ?? {}
  return {
    baseURL: viteEnv.VITE_BACKEND_URL || 'http://127.0.0.1:19200',
    token: viteEnv.VITE_BACKEND_TOKEN || '',
  }
}

export async function initializeBackendConnection(): Promise<void> {
  const fallback = fallbackBackendConnection()
  if (typeof window === 'undefined' || !window.api?.getBackendConnection) {
    backendConnection = fallback
    return
  }
  try {
    const connection = await window.api.getBackendConnection()
    backendConnection = connection.baseURL
      ? { baseURL: connection.baseURL, token: connection.token || '' }
      : fallback
  } catch (error) {
    console.warn('Failed to initialize backend connection:', error)
    backendConnection = fallback
  }
}

function getBackendConnection(): BackendConnection {
  return backendConnection ?? fallbackBackendConnection()
}

export function getBaseURL(): string {
  return getBackendConnection().baseURL
}

export function getApiToken(): string {
  return getBackendConnection().token
}

// JSON 请求和流式请求共用同一套序列化。上传用 FormData，交给浏览器生成边界。
type RequestOptions = RequestInit & { json?: object }

export function authenticatedFetch(
  input: RequestInfo | URL,
  { json, ...options }: RequestOptions = {},
): Promise<Response> {
  const headers = new Headers(options.headers)
  if (json !== undefined) {
    headers.set('Content-Type', 'application/json')
    options.body = JSON.stringify(json)
  }
  const token = getApiToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  // Old file responses may be cached without CORS headers or for a past session.
  return fetch(input, { cache: 'no-store', ...options, headers })
}

export class ApiError extends Error {
  readonly localized: LocalizedMessage
  stage?: string
  detail?: string
  code?: string
  status?: number

  constructor(
    message: string | LocalizedMessage,
    stage?: string,
    detail?: string,
    code?: string,
    status?: number,
  ) {
    const localized = typeof message === 'string' ? errorNotice(message) : message
    super(typeof message === 'string' ? redactDetail(message) : present(message))
    this.localized = localized.detail ? { ...localized, detail: redactDetail(localized.detail) } : localized
    this.name = 'ApiError'
    this.stage = stage
    this.detail = detail && redactDetail(detail)
    this.code = code
    this.status = status
  }
}

export type ApiResult<T> =
  | { data: T; error: null }
  | { data: null; error: ApiError }

export async function apiFetch<T>(
  path: string,
  options?: RequestOptions,
): Promise<ApiResult<T>> {
  try {
    const response = await authenticatedFetch(`${getBaseURL()}${path}`, options)
    if (!response.ok) {
      const payload = await response.json().catch(() => ({} as Record<string, unknown>))
      return apiFailure(apiErrorFromResponse(response.status, payload))
    }
    return apiSuccess(await response.json() as T)
  } catch (error) {
    return apiFailure(error)
  }
}

export function apiSuccess<T>(data: T): ApiResult<T> {
  return { data, error: null }
}

export function apiFailure<T = never>(error: unknown): ApiResult<T> {
  return { data: null, error: toApiError(error) }
}

export async function toApiResult<T>(promise: Promise<T>): Promise<ApiResult<T>> {
  try {
    return apiSuccess(await promise)
  } catch (error) {
    return apiFailure(error)
  }
}

export async function requireData<T>(
  resultPromise: Promise<ApiResult<T>>,
): Promise<T> {
  const result = await resultPromise
  if (result.error) throw result.error
  return result.data
}

export type UploadProgressCallback = (percent: number, phase: 'upload' | 'processing') => void

export async function uploadFile(
  file: File,
  onProgress?: UploadProgressCallback,
): Promise<ApiResult<UploadResponse>> {
  return toApiResult(uploadFileData(file, onProgress))
}

async function uploadFileData(
  file: File,
  onProgress?: UploadProgressCallback,
): Promise<UploadResponse> {
  if (!onProgress) {
    const formData = new FormData()
    formData.append('file', file)
    return requireData(apiFetch<UploadResponse>('/files/upload', {
      method: 'POST',
      body: formData,
    }))
  }
  return new Promise<UploadResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${getBaseURL()}/files/upload`)
    const token = getApiToken()
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        // Cap upload phase at 85% — remaining 15% is server-side processing
        onProgress(Math.min(85, Math.round((e.loaded / e.total) * 85)), 'upload')
      }
    }
    xhr.upload.onload = () => {
      // All bytes sent, server is now processing (e.g. PDF → images)
      onProgress(85, 'processing')
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100, 'processing')
        try { resolve(JSON.parse(xhr.responseText) as UploadResponse) }
        catch { reject(new ApiError({ key: 'issue.operation', detail: 'Invalid JSON response' })) }
      } else {
        let body = {}
        try { body = JSON.parse(xhr.responseText) } catch { /* use the HTTP status */ }
        reject(apiErrorFromResponse(xhr.status, body))
      }
    }
    xhr.onerror = () => reject(new ApiError({ key: 'runtime.api.networkError' }))
    const formData = new FormData()
    formData.append('file', file)
    xhr.send(formData)
  })
}

export function apiErrorFromResponse(
  status: number,
  response: unknown,
): ApiError {
  const payload = (response && typeof response === 'object' ? response : {}) as Record<string, unknown>
  const raw = payload.error ?? payload.detail
  const message: LocalizedMessage = isLocalized(raw)
    ? raw
    : { key: 'issue.request', params: { status }, detail: typeof raw === 'string' ? raw : undefined }
  const stage = typeof payload.stage === 'string' ? payload.stage : undefined
  const code = typeof payload.code === 'string' ? payload.code : undefined
  return new ApiError(message, stage, message.detail ?? undefined, code, status)
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  if (
    typeof error === 'object'
    && error !== null
    && 'name' in error
    && (error as { name?: unknown }).name === 'AbortError'
  ) {
    return new ApiError('aborted', undefined, undefined, 'aborted')
  }
  return new ApiError(errorNotice(error))
}

export function getFileURL(fileId: string): string {
  return `${getBaseURL()}/files/${fileId}`
}

export async function fetchPdfPageBlob(
  fileId: string,
  options: {
    pageIndex: number
    targetWidth: number
    rotation: 0 | 90 | 180 | 270
  },
  signal?: AbortSignal,
): Promise<ApiResult<Blob>> {
  const query = new URLSearchParams({
    page_index: String(options.pageIndex),
    target_width: String(options.targetWidth),
    rotation: String(options.rotation),
  })
  return fetchMediaBlob(`${getFileURL(fileId)}/pdf-page?${query.toString()}`, signal)
}

export function fetchImageThumbnailBlob(
  fileId: string,
  signal?: AbortSignal,
): Promise<ApiResult<Blob>> {
  return fetchMediaBlob(`${getFileURL(fileId)}/thumbnail`, signal)
}

export function fetchFileBlob(fileId: string, signal?: AbortSignal): Promise<ApiResult<Blob>> {
  return fetchMediaBlob(getFileURL(fileId), signal)
}

export async function fetchMediaBlob(url: string, signal?: AbortSignal): Promise<ApiResult<Blob>> {
  try {
    const response = await authenticatedFetch(url, { signal })
    if (!response.ok) {
      const payload = await response.json().catch(() => ({} as Record<string, unknown>))
      return apiFailure(apiErrorFromResponse(response.status, payload))
    }
    return apiSuccess(await response.blob())
  } catch (error) {
    return apiFailure(error)
  }
}
