import type { components } from '../models/openapi'

export type LocalizedMessage = components['schemas']['LocalizedMessage']

// Only UI compositions can nest. The API and SQLite use flat parameters.
export interface Notice {
  key: string
  params?: Record<string, string | number | LocalizedMessage | LocalizedMessage[]>
  detail?: string | null
}

export function notice(key: string, params?: Notice['params']): Notice {
  return { key, params }
}

export function redactDetail(text: string): string {
  return text
    .replace(/^([ \t]*(?:set-cookie|cookie|(?:proxy-)?authorization)[ \t]*:[ \t]*(?:(?:bearer|basic)[ \t]+)?)[^\r\n]+/gim, '$1[redacted]')
    .replace(/(\b(?:authorization|proxy-authorization|(?:\w+_)?api[-_]?key|access[-_]?token|refresh[-_]?token|token|password|secret|cookie)\b["']?\s*[:=]\s*(?:bearer\s+|basic\s+)?|\bbearer\s+)(?:"(?:\\.|[^"\\\r\n])*(?:"|$)|'(?:\\.|[^'\\\r\n])*(?:'|$)|\[redacted\]|[^\s,"'&;\]}]+)/gim, '$1[redacted]')
    .replace(/\b(?:sk|sk-proj)-[\w-]{8,}/g, '[redacted]')
    .slice(0, 4096)
}

export function isLocalized(value: unknown): value is LocalizedMessage {
  if (!value || typeof value !== 'object' || !('key' in value) || typeof value.key !== 'string') return false
  if ('detail' in value && value.detail != null && typeof value.detail !== 'string') return false
  if (!('params' in value) || value.params === undefined) return true
  return !!value.params && typeof value.params === 'object' && !Array.isArray(value.params)
    && Object.values(value.params).every(item => typeof item === 'number' || typeof item === 'string')
}

export function errorNotice(error: unknown): LocalizedMessage {
  if (error && typeof error === 'object' && 'localized' in error && isLocalized(error.localized)) {
    const item = error.localized
    return item.detail ? { ...item, detail: redactDetail(item.detail) } : item
  }
  const text = error instanceof Error ? error.message : String(error)
  if (text === 'Failed to fetch') return { key: 'recognize.error.backendDown' }
  return { key: 'issue.operation', detail: redactDetail(text) }
}

export function technicalDetail(message: Notice): string {
  const chunks = [message.detail]
  for (const param of Object.values(message.params ?? {})) {
    if (Array.isArray(param)) chunks.push(...param.map(item => item.detail))
    else if (isLocalized(param)) chunks.push(param.detail)
  }
  return redactDetail(chunks.filter(Boolean).join('\n'))
}

export function distinctMessages(items: LocalizedMessage[]): LocalizedMessage[] {
  const unique = new Map<string, LocalizedMessage>()
  for (const item of items) {
    const params = Object.entries(item.params ?? {}).sort(([a], [b]) => a.localeCompare(b))
    unique.set(JSON.stringify([item.key, params, item.detail ?? null]), item)
  }
  return [...unique.values()]
}
