import {
  TOKEN_PATTERN,
  isMetadataLine,
  stripInlineComment,
  isPlayableToken,
  findJianpuNoteSpans,
} from './jianpuPlayback'
import { TUPLET_TOKEN, chordBlockLineIndexes, findChordBlockRange, lyricBlockLineIndexes, maskJianpuChordBlocks, maskJianpuLyricBlocks } from './jianpuSyntax'

const PITCH_OCTAVE_PATTERN = /([1-7])([',]*)/g

// 调号 token:1=X(X=[A-G] 后跟至多一个 # 或 b)，须是独立 token(前后为行首/空白/
// 小节线)，因此能识别独占一行的 1=G、紧跟 | 之后的 1=G，以及多字符调号 1=Bb/1=F#。
// 词表与后端 domain/transpose/rekey_pitch.py 的 _KEY_TOKEN 及解析器 _is_key_name 保持一致。
const KEY_HEAD_SOURCE = '1\\s*=\\s*'
const KEY_NAME_SOURCE = '[A-G](?:#|b)?'
const KEY_TOKEN_PATTERN = new RegExp(`${KEY_HEAD_SOURCE}(${KEY_NAME_SOURCE})`, 'g')
// 「打了一半的调号」：1= 后面的调名可以缺失或只写了字母。与上面同源拼装，避免两条
// 正则各自演化后判定互相矛盾。
const KEY_PREFIX_PATTERN = new RegExp(`${KEY_HEAD_SOURCE}[A-G]?`, 'g')

// 检测文本中所有调号 token 的(行号, 调号)。行内注释与歌词行内的 1=X 不算调号，
// 否则「// 1=G」这类文本会白发一次转调请求。
export function detectKeyChanges(text: string): Array<{ lineIndex: number; key: string }> {
  const changes: Array<{ lineIndex: number; key: string }> = []
  const lines = maskJianpuChordBlocks(maskJianpuLyricBlocks(text)).replace(/\r\n?/g, '\n').split('\n')
  for (let i = 0; i < lines.length; i++) {
    const line = stripInlineComment(lines[i])
    if (!line.trim()) continue
    if (isLyricOrTextLine(line)) continue
    for (const match of line.matchAll(KEY_TOKEN_PATTERN)) {
      const start = match.index ?? 0
      const end = start + match[0].length
      const prevOk = start === 0 || /[\s|]/.test(line[start - 1])
      const nextOk = end === line.length || /[\s|]/.test(line[end])
      if (prevOk && nextOk) changes.push({ lineIndex: i, key: match[1] })
    }
  }
  return changes
}

// 歌词行(L:)与文本行(@text)可能含 1=X 字样，但它们不是调号。
// 不能直接用 isMetadataLine：调号行本身就是 metadata，正是我们要找的目标。
function isLyricOrTextLine(line: string): boolean {
  const trimmed = line.trim()
  return trimmed.startsWith('/L:') || trimmed.startsWith('/C:') || trimmed.startsWith('L:') || trimmed.startsWith('@text ')
}

/**
 * 把 before 中的一个偏移映射到 after 中的对应位置。
 *
 * 转调会重写文档中间的一段，用「整篇长度差」平移光标会在光标位于改动区之前时
 * 把它推到没动过的文本后面。这里按公共前后缀分三种情形处理：
 * 改动区之前不动、改动区之后平移、改动区之内钳到区末。
 */
export function remapOffset(before: string, after: string, offset: number): number {
  if (before === after) return offset
  const clamped = Math.max(0, Math.min(offset, before.length))
  const shorter = Math.min(before.length, after.length)
  let prefix = 0
  while (prefix < shorter && before[prefix] === after[prefix]) prefix += 1
  if (clamped <= prefix) return clamped
  let suffix = 0
  while (
    suffix < shorter - prefix
    && before[before.length - 1 - suffix] === after[after.length - 1 - suffix]
  ) {
    suffix += 1
  }
  if (clamped >= before.length - suffix) return clamped + (after.length - before.length)
  return after.length - suffix
}

export type KeyEditVerdict = 'unchanged' | 'no-key' | 'key-removed' | 'transposable'

/**
 * 一次编辑相对基线的调号判定。
 *
 * - unchanged：调号值序列没变，无需转调。
 * - no-key：新文本里还有打了一半的调号（如 1=、1=E5），调号数却变少了。
 * - key-removed：调号被删干净了，没留残片。后端会把被删调号管辖的音符回退到
 *   此刻真正生效的调，所以这一类必须发请求。
 * - transposable：调号序列变了且新文本仍有完整调号。
 *
 * unchanged 与 no-key 多为打字中间态，调用方应当保留基线，否则最初那个「编辑前的
 * 合法文本」会被中间态换掉，真正的换调就再也找不到旧调。
 *
 * 判定刻意宽松——真正的区间定位与转调由后端负责；多发一次请求只是浪费，
 * 漏发则功能失效。
 */
export function classifyKeyEdit(oldText: string, newText: string): KeyEditVerdict {
  const oldKeys = detectKeyChanges(oldText).map((item) => item.key)
  const newKeys = detectKeyChanges(newText).map((item) => item.key)
  const changed = oldKeys.length !== newKeys.length
    || oldKeys.some((key, index) => key !== newKeys[index])
  if (!changed) return 'unchanged'
  // 新文本不含任何可演奏音符时无音可转（典型如清空整篇、删到只剩元数据），
  // 不应发转调请求——否则后端只能回 no_key_token，反而把自动保存卡死。
  if (findJianpuNoteSpans(newText).length === 0) return 'unchanged'
  if (newKeys.length >= oldKeys.length) return 'transposable'
  // 调号变少了：可能是删干净，也可能是正打到一半。中间态一定留着 1= 残片，
  // 删除则不留——只有后者能让后端定出回退目标。
  return hasUnfinishedKey(newText) ? 'no-key' : 'key-removed'
}

// 是否存在「1= 已敲下但调名尚未成形」的位置。逐行剔除注释与歌词后，比较完整调号
// 与 1= 前缀的出现次数：前缀多于完整调号即说明有一处还没写完。
function hasUnfinishedKey(text: string): boolean {
  const masked = maskJianpuChordBlocks(maskJianpuLyricBlocks(text))
  for (const rawLine of masked.replace(/\r\n?/g, '\n').split('\n')) {
    const line = stripInlineComment(rawLine)
    if (!line.trim()) continue
    if (isLyricOrTextLine(line)) continue
    const full = Array.from(line.matchAll(KEY_TOKEN_PATTERN)).length
    const prefixes = Array.from(line.matchAll(KEY_PREFIX_PATTERN)).length
    if (prefixes > full) return true
  }
  return false
}

function shiftOctaveChars(octaveChars: string, direction: number): string {
  const up = (octaveChars.match(/'/g) || []).length
  const down = (octaveChars.match(/,/g) || []).length
  const net = up - down + direction
  return "'".repeat(Math.max(0, net)) + ','.repeat(Math.max(0, -net))
}

function replacePitches(s: string, direction: number): string {
  return s.replace(PITCH_OCTAVE_PATTERN, (_match, digit: string, octaveChars: string) => {
    return `${digit}${shiftOctaveChars(octaveChars, direction)}`
  })
}

function transformToken(token: string, direction: number): string {
  const group = TUPLET_TOKEN.exec(token)
  if (group) {
    const start = token.indexOf('$') + 1
    const end = start + group[2].length
    return token.slice(0, start) + replacePitches(token.slice(start, end), direction) + token.slice(end)
  }
  if (!isPlayableToken(token)) return token
  return replacePitches(token, direction)
}

export function transposeOctave(text: string, direction: 1 | -1): string {
  const normalized = text.replace(/\r\n?/g, '\n')
  const lyricLines = lyricBlockLineIndexes(normalized)
  const chordLines = chordBlockLineIndexes(normalized)
  const lines = normalized.split('\n')
  return lines
    .map((line, index) => {
      if (lyricLines.has(index)) return line
      if (chordLines.has(index)) return line
      const code = stripInlineComment(line)
      if (isMetadataLine(code)) return line
      const comment = line.slice(code.length)
      const transformed = code.replace(TOKEN_PATTERN, (match) => transformToken(match, direction))
      return transformed + comment
    })
    .join('\n')
}

const PITCH_CLASS: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 }
const SHARP_SPELLINGS: ReadonlyArray<readonly [string, number]> = [
  ['C', 0], ['C', 1], ['D', 0], ['D', 1], ['E', 0], ['F', 0],
  ['F', 1], ['G', 0], ['G', 1], ['A', 0], ['A', 1], ['B', 0],
]
const FLAT_SPELLINGS: ReadonlyArray<readonly [string, number]> = [
  ['C', 0], ['D', -1], ['D', 0], ['E', -1], ['E', 0], ['F', 0],
  ['G', -1], ['G', 0], ['A', -1], ['A', 0], ['B', -1], ['B', 0],
]
const FLAT_KEYS = new Set(['F', 'Bb', 'Eb', 'Ab', 'Db', 'Gb', 'Cb'])
const ROOT_RE = /^([A-G])((?:##|bb|#|b)?)(.*)$/
const BASS_RE = /^([A-G])((?:##|bb|#|b)?)$/
const BRACE_CHORD_RE = /^([whqs]|d{1,5})?\{([^{}]+)\}$/
const FRAC_CHORD_RE = /^(\d+\/\d+\$)([^$]+)(\$)$/
const BARE_CHORD_RE = /^([whqs]|d{1,5})?(.*)$/

function transposePitchToken(step: string, symbol: string, semitones: number, preferFlats: boolean): string {
  const alter = symbol.includes('#') ? symbol.length : symbol.includes('b') ? -symbol.length : 0
  const pitch = (((PITCH_CLASS[step] + alter + semitones) % 12) + 12) % 12
  const [nextStep, nextAlter] = (preferFlats ? FLAT_SPELLINGS : SHARP_SPELLINGS)[pitch]
  const sign = nextAlter > 0 ? '#'.repeat(nextAlter) : nextAlter < 0 ? 'b'.repeat(-nextAlter) : ''
  return nextStep + sign
}

function transposeChordLabel(label: string, semitones: number, preferFlats: boolean): string {
  const leading = /^\s*/.exec(label)?.[0] ?? ''
  const trailing = /\s*$/.exec(label)?.[0] ?? ''
  const body = label.trim()
  const slash = body.lastIndexOf('/')
  const head = slash >= 0 ? body.slice(0, slash) : body
  const tail = slash >= 0 ? body.slice(slash + 1) : ''
  const root = ROOT_RE.exec(head)
  if (!root) return label
  const rootText = transposePitchToken(root[1], root[2], semitones, preferFlats)
  const bass = BASS_RE.exec(tail)
  const bassText = bass ? transposePitchToken(bass[1], bass[2], semitones, preferFlats) : tail
  const suffix = slash >= 0 ? `/${bassText}` : ''
  return leading + rootText + root[3] + suffix + trailing
}

function transposeBracedChordToken(token: string, semitones: number, preferFlats: boolean): string | null {
  const brace = BRACE_CHORD_RE.exec(token)
  if (!brace) return null
  if (brace[2] === '0') return token
  const moved = transposeChordLabel(brace[2], semitones, preferFlats)
  return `${brace[1] ?? ''}{${moved}}`
}

function transposeFractionChordToken(token: string, semitones: number, preferFlats: boolean): string | null {
  const frac = FRAC_CHORD_RE.exec(token)
  if (!frac) return null
  const inner = frac[2].replace(/^\{|\}$/g, '')
  if (inner === '0') return token
  const moved = transposeChordLabel(inner, semitones, preferFlats)
  return `${frac[1]}${frac[2].startsWith('{') ? `{${moved}}` : moved}${frac[3]}`
}

function transposeChordToken(token: string, semitones: number, preferFlats: boolean): string {
  if (!token || token === '|' || token === '&') return token
  const braced = transposeBracedChordToken(token, semitones, preferFlats)
  if (braced !== null) return braced
  const fraction = transposeFractionChordToken(token, semitones, preferFlats)
  if (fraction !== null) return fraction
  const bare = BARE_CHORD_RE.exec(token)
  if (!bare || bare[2] === '0') return token
  return `${bare[1] ?? ''}${transposeChordLabel(bare[2], semitones, preferFlats)}`
}

function skipInlineClose(text: string, start: number, close: string, forbidOpen: boolean): number {
  let j = start + 1
  while (j < text.length && text[j] !== close && text.charCodeAt(j) !== 10 && text.charCodeAt(j) !== 13) {
    if (forbidOpen && text[j] === '{') return -1
    j += 1
  }
  return j < text.length && text[j] === close ? j + 1 : -1
}

function skipChordGroup(body: string, start: number): number {
  if (body[start] === '{') return skipInlineClose(body, start, '}', true)
  if (body[start] === '$') return skipInlineClose(body, start, '$', false)
  return -1
}

// 与后端 mask_inline_groups 对齐：跳过 {..} 与 $..$ 内部空白，避免带空格/& 的和弦标签被切碎。
function splitChordBodyPieces(body: string): string[] {
  const pieces: string[] = []
  let i = 0
  while (i < body.length) {
    const start = i
    if (/\s/.test(body[i])) {
      while (i < body.length && /\s/.test(body[i])) i += 1
      pieces.push(body.slice(start, i))
      continue
    }
    while (i < body.length && !/\s/.test(body[i])) {
      const next = skipChordGroup(body, i)
      if (next >= 0) { i = next; continue }
      i += 1
    }
    pieces.push(body.slice(start, i))
  }
  return pieces
}

export function transposeChordLabels(text: string, semitones: number, targetKey = 'C'): string {
  const preferFlats = FLAT_KEYS.has(targetKey) || targetKey.endsWith('b')
  const pieces: string[] = []
  let previousEnd = 0
  let from = 0
  while (from < text.length) {
    const { start, end } = findChordBlockRange(text, from)
    if (start < 0) break
    const bodyStart = start + 3
    const limit = end < start ? text.length : end
    const moved = splitChordBodyPieces(text.slice(bodyStart, limit))
      .map(part => transposeChordToken(part, semitones, preferFlats))
      .join('')
    pieces.push(text.slice(previousEnd, bodyStart), moved)
    previousEnd = limit
    from = end < start ? text.length : end + 1
  }
  pieces.push(text.slice(previousEnd))
  return pieces.join('')
}
