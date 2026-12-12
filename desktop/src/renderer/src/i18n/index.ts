import runtimeMessages from './messages.json'
import type { Notice } from './notice'
import { computed, ref } from 'vue'
import { dateEnUS, dateZhCN, enUS, zhCN } from 'naive-ui'
import enUSMessages from './locales/en-US'
import zhCNMessages from './locales/zh-CN'

export type LocaleCode = 'zh-CN' | 'en-US'

export const LOCALE_STORAGE_KEY = 'score-trans-locale'

export const LOCALE_OPTIONS: { value: LocaleCode; label: string }[] = [
  { value: 'zh-CN', label: '简体中文' },
  { value: 'en-US', label: 'English' },
]

const MESSAGES: Record<LocaleCode, unknown> = {
  'zh-CN': zhCNMessages,
  'en-US': enUSMessages,
}

export function isLocaleCode(value: unknown): value is LocaleCode {
  return value === 'zh-CN' || value === 'en-US'
}

function systemLocale(): LocaleCode {
  try {
    const tag = navigator.language || ''
    return tag.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en-US'
  } catch {
    return 'zh-CN'
  }
}

function loadLocale(): LocaleCode {
  try {
    const raw = localStorage.getItem(LOCALE_STORAGE_KEY)
    if (isLocaleCode(raw)) return raw
  } catch {
    // localStorage may be unavailable in restricted renderer contexts.
  }
  return systemLocale()
}

export const locale = ref<LocaleCode>(loadLocale())

export function setLocale(next: LocaleCode): void {
  locale.value = next
  try {
    localStorage.setItem(LOCALE_STORAGE_KEY, next)
  } catch {
    // The preference stays effective for the current session.
  }
  void window.api.setLocale(next).catch(() => undefined)
}

/**
 * Reconciles the renderer locale with the main process copy. The main process
 * owns the persisted file; the renderer only caches it for a first-paint value.
 */
export async function initLocale(): Promise<void> {
  let stored: LocaleCode | null = null
  try {
    const raw = localStorage.getItem(LOCALE_STORAGE_KEY)
    if (isLocaleCode(raw)) stored = raw
  } catch {
    stored = null
  }
  try {
    const fromMain = await window.api.getLocale()
    // The main process owns the persisted file; the renderer only caches it so the
    // first paint already uses the right language.
    if (stored === null && isLocaleCode(fromMain)) {
      locale.value = fromMain
    }
  } catch {
    // Keep the cached renderer value when the main process is unreachable.
  }
}

type MessageVars = Notice['params']

const catalog: Record<string, string[]> = runtimeMessages
const singular: Record<string, string> = {
  'warning.anchor': 'On page {page}, 1 marking is not linked to the notation. Review it in source correction mode.',
  'warning.anchorUnknown': 'One unlinked marking has no source page number. Review it in source correction mode.',
  'convert.history.restored': 'Restored 1 page',
  'app.log.runErrors': '1 run error',
  'app.log.errorsCount': '1 error',
  'app.log.warningsCount': '1 warning',
  'app.log.syntaxErrors': 'Syntax Error {count}',
  'app.log.durationWarnings': 'Duration Warning {count}',
  'recognize.publication.doneWithWarnings': 'Continuous A4 score generated with 1 validation warning',
  'recognize.publication.blocked': 'Recognition saved. Correct 1 error before generating continuous A4 pages. First issue: {detail}',
  'recognize.progress.parallel': '1 background task (including queued)',
  'recognize.transcription.savedForRetry': 'Saved recognition results for 1 page. You can retry transcription.',
  'progress.aiPrepared': 'Prepared 1 page',
  'warning.unmapped': 'Page {page} has 1 unmapped notehead. Correct the source and recognize it again.',
  'warning.unmappedSource': 'The score has 1 unmapped notehead. Correct the source and recognize it again.',
}

export function present(message: Notice): string {
  return presentFor(locale.value, message)
}

function presentFor(language: LocaleCode, message: Notice): string {
  const { key, params } = message
  const translate = (key: string, vars?: MessageVars) => translateFor(language, key, vars)
  const text = translate(key, params)
  const parts: string[] = []
  if (params?.filename && key.startsWith('convert.history.')) parts.push(String(params.filename))
  if (params?.sourcePage) parts.push(translate('issue.page', { page: params.sourcePage }))
  if (params?.partNumber) parts.push(translate('issue.part', { part: params.partNumber }))
  if (params?.measureNumber) parts.push(translate('components.syntaxDiagnosticPanel.measureLabel', { n: params.measureNumber }))
  if (params?.line && params.column && key !== 'issue.xml') {
    parts.push(translate('issue.location', { line: params.line, column: params.column }))
  }
  parts.push(text === key ? translate('issue.operation') : text)
  return parts.join(' · ')
}

function lookup(source: unknown, key: string): unknown {
  let current: unknown = source
  for (const segment of key.split('.')) {
    if (typeof current !== 'object' || current === null) return undefined
    current = (current as Record<string, unknown>)[segment]
  }
  return current
}

export function t(key: string, vars?: MessageVars): string {
  return translateFor(locale.value, key, vars)
}

export function translateFor(language: LocaleCode, key: string, vars?: MessageVars): string {
  const english = language === 'en-US'
  const count = vars?.count ?? vars?.n
  const raw = (english && count === 1 ? singular[key] : undefined)
    ?? (Object.hasOwn(catalog, key) ? catalog[key][english ? 1 : 0] : lookup(MESSAGES[language], key))
  if (typeof raw !== 'string') return key
  if (!vars) return raw
  return raw.replace(/\{(\w+)\}/g, (match, name: string) => {
    if (!Object.hasOwn(vars, name)) return match
    const value = vars[name]
    if (Array.isArray(value)) {
      const separator = name === 'locations'
        ? translateFor(language, 'components.jianpuPlayer.mutedLaneSeparator')
        : english ? ', ' : '、'
      return value.map(item => presentFor(language, item)).join(separator)
    }
    if (typeof value === 'object') return presentFor(language, value)
    return String(value)
  })
}

export const naiveLocale = computed(() => (locale.value === 'zh-CN' ? zhCN : enUS))

export const naiveDateLocale = computed(() => (locale.value === 'zh-CN' ? dateZhCN : dateEnUS))
