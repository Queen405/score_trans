import type { LocalizedMessage } from '../i18n/notice'
import type { TaskPage } from '../models/workspace'

// 只复制预定义的故障特征。日志路径、文件名、服务响应和任意参数都留在本机。
const signals: Array<[RegExp, string]> = [
  [/OutOfMemoryError|Java heap space/i, 'OutOfMemoryError'],
  [/No regularly spaced lines found/i, 'No regularly spaced lines found'],
  [/Too few black pixels/i, 'Too few black pixels'],
  [/No system found/i, 'No system found'],
  [/too low interline value/i, 'too low interline value'],
  [/too high interline value/i, 'too high interline value'],
  [/声部数量不一致|part count mismatch/i, 'parts'],
  [/SIGraph\.computeContextualGrade/i, 'SIGraph.computeContextualGrade'],
  [/RunTable\.afterUnmarshal/i, 'RunTable.afterUnmarshal'],
  [/UnmarshalException/i, 'UnmarshalException'],
  [/FileSystemAlreadyExistsException/i, 'FileSystemAlreadyExistsException'],
  [/NullPointerException/i, 'NullPointerException'],
]

const descriptions = new Set([
  'issue.omr', 'issue.omrExport', 'issue.omrInternal', 'issue.ai', 'issue.ocr',
  'issue.java', 'issue.render', 'issue.syntax', 'issue.measures', 'issue.pdf',
  'issue.upload', 'issue.poll', 'issue.recovery', 'issue.history', 'issue.file',
  'issue.noNotes', 'issue.validation', 'issue.auth', 'recognize.error.submitInterrupted',
  'recognize.error.backendDown', 'recognize.message.fileLostPatch',
])

const stages = new Set([
  'LOAD', 'BINARY', 'SCALE', 'GRID', 'HEADERS', 'STEM_SEEDS', 'BEAMS', 'LEDGERS', 'HEADS',
  'STEMS', 'REDUCTION', 'CUE_BEAMS', 'MEASURES', 'CHORDS', 'CURVES', 'SYMBOLS', 'LINKS',
  'RHYTHMS', 'PAGE',
])

type Hint = { key: string; params?: Record<string, string | number> }

const aliases = new Map([
  ['issue.fileId', 'issue.file'],
  ['issue.uploadFile', 'issue.upload'],
  ['issue.uploadLimit', 'issue.upload'],
])

function positiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0
}

// 每类错误只带上有明确含义的数字或已知阶段，忽略原始消息的其他字段。
type ParameterHint = (params: NonNullable<LocalizedMessage['params']>) => Hint | null
const parameterHints = new Map<string, ParameterHint>([
  ['issue.timeout', ({ step, seconds }) =>
    typeof step === 'string' && stages.has(step) && positiveInt(seconds)
      ? { key: 'issue.timeout', params: { step, seconds } }
      : { key: 'components.aiAssistant.timeout' }],
  ['issue.resolution', ({ pixels }) =>
    positiveInt(pixels) ? { key: 'issue.resolution', params: { pixels } } : null],
  ['issue.xml', ({ line, column }) =>
    positiveInt(line) && positiveInt(column) ? { key: 'issue.xml', params: { line, column } } : null],
  ['issue.request', ({ status }) =>
    positiveInt(status) && status >= 400 && status < 600 ? { key: 'issue.request', params: { status } } : null],
])

function detailHint({ key, detail }: LocalizedMessage): Hint {
  if (key === 'issue.render') {
    const width = detail?.match(/第\s*(\d{1,6})\s*小节符号超出页面可用宽度/)
    if (width) return { key: 'components.aiAssistant.width', params: { n: width[1] } }
  }
  const signal = signals.find(([pattern]) => pattern.test(detail ?? ''))?.[1]
  if (signal === 'parts') return { key: 'components.aiAssistant.parts' }
  if (signal) return { key: 'components.aiAssistant.signal', params: { signal } }
  const status = detail?.match(/\b(?:HTTP(?:\/\d(?:\.\d)?)?|status[ _]?(?:code)?)\b[^\d\r\n]{0,6}([45]\d\d)\b/i)
  if (status) return { key: 'issue.request', params: { status: Number(status[1]) } }
  return { key: descriptions.has(key) ? key : aliases.get(key) ?? 'issue.operation' }
}

export function assistantIssue(page: TaskPage | null): Hint | null {
  if (page?.status !== 'failed') return null
  const issue = page.errorMessage.find(item => item.key.startsWith('issue.') && item.key !== 'issue.operation')
    ?? page.progressMessage ?? page.errorMessage[0]
  if (!issue) return { key: 'issue.operation' }
  return parameterHints.get(issue.key)?.(issue.params ?? {}) ?? detailHint(issue)
}
