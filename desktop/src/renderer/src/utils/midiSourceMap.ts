export interface SourceRange { start: number; end: number }
interface MeasureVisit { tick: number; endTick: number; scoreTick: number }
interface SourceOnset { scoreTick: number; scoreGroup: number; ranges: SourceRange[] }
export interface PlaybackEvent {
  id: string
  partIndex: number
  staff: string | null
  voice: string
  startTick: number
  endTick: number
  ranges: SourceRange[]
}
export interface MidiSourceMap {
  version: 2
  textHash: string | null
  measures: MeasureVisit[]
  onsets: Map<number, SourceOnset>
  events: PlaybackEvent[]
}
export interface PlaybackHighlight {
  ranges: SourceRange[]
  textHash: string | null
  focusRange: SourceRange | null
  focusEventId: string | null
}
export function emptyPlaybackHighlight(textHash: string | null = null): PlaybackHighlight {
  return { ranges: [], textHash, focusRange: null, focusEventId: null }
}
interface Marker { type: string; ticks: number; text: string }
const PREFIX = 'score-trans-playback:'
const integer = (value: unknown): value is number => Number.isSafeInteger(value) && Number(value) >= 0
function validRanges(value: unknown): value is SourceRange[] {
  return Array.isArray(value) && value.every((r) => r && integer(r.start) && integer(r.end) && r.end > r.start)
}

type Fields = Record<string, unknown>

function hasFields(value: unknown): value is Fields {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function hasName(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

function eventAt(data: Fields, tick: number): PlaybackEvent | null {
  const { event_id: id, part_index: partIndex, voice, staff, ranges, end_tick: endTick } = data
  if (!hasName(id) || !integer(partIndex)) return null
  if (staff !== null && typeof staff !== 'string') return null
  if (!hasName(voice)) return null
  if (!integer(endTick) || endTick <= tick || !validRanges(ranges)) return null
  return { id, partIndex, staff, voice, startTick: tick, endTick, ranges }
}

/** 每个 MIDI 独立解析。先保存装饰音发音位置，最后再补齐没有真实起音的刻度。 */
class MidiMapReader {
  private textHash: string | null | undefined
  private readonly measures: MeasureVisit[] = []
  private readonly onsets = new Map<number, SourceOnset>()
  private readonly aliases = new Map<number, SourceOnset>()
  private readonly events: PlaybackEvent[] = []
  private readonly ids = new Set<string>()

  accept({ ticks, text }: Marker): boolean {
    if (!integer(ticks)) return false
    const data: unknown = JSON.parse(text.slice(PREFIX.length))
    if (!hasFields(data)) return false
    switch (data.kind) {
      case 'document': return this.document(ticks, data)
      case 'measure': return this.measure(ticks, data)
      case 'onset': return this.onset(ticks, data)
      default: return false
    }
  }

  private document(tick: number, data: Fields): boolean {
    if (this.textHash !== undefined || tick !== 0 || data.version !== 2) return false
    if (data.source_kind === 'score') {
      this.textHash = null
      return true
    }
    const hash = data.text_hash
    if (data.source_kind !== 'text' || typeof hash !== 'string' || !/^[a-f0-9]{64}$/.test(hash)) return false
    this.textHash = hash
    return true
  }

  private measure(tick: number, { score_tick: scoreTick, end_tick: endTick }: Fields): boolean {
    if (!integer(scoreTick) || !integer(endTick) || endTick <= tick) return false
    this.measures.push({ tick, scoreTick, endTick })
    return true
  }

  private onset(tick: number, data: Fields): boolean {
    if (this.textHash === undefined || this.onsets.has(tick)) return false
    const { score_tick: scoreTick, score_group: scoreGroup, ranges, events } = data
    if (!integer(scoreTick) || !integer(scoreGroup) || !validRanges(ranges)) return false
    if (!Array.isArray(events) || !events.length) return false
    const onset = { scoreTick, scoreGroup, ranges }
    this.onsets.set(tick, onset)
    return events.every(value => this.addEvent(tick, value, onset))
  }

  private addEvent(start: number, data: unknown, onset: SourceOnset): boolean {
    if (!hasFields(data)) return false
    const event = eventAt(data, start)
    if (!event || this.ids.has(event.id)) return false
    const attacks = data.attack_ticks
    if (attacks !== undefined) {
      if (!Array.isArray(attacks) || !attacks.every(tick => integer(tick) && tick > start && tick < event.endTick)) return false
      for (const tick of attacks) {
        if (!this.aliases.has(tick)) this.aliases.set(tick, onset)
      }
    }
    this.ids.add(event.id)
    this.events.push(event)
    return true
  }

  private validTimeline(): boolean {
    const measures = this.measures.sort((a, b) => a.tick - b.tick)
    if (measures[0]?.tick !== 0) return false
    if (measures.some((m, i) => i > 0 && measures[i - 1]!.endTick !== m.tick)) return false
    for (const [tick, onset] of this.onsets) {
      const visit = findVisit(measures, tick)
      if (!visit || Math.abs(onset.scoreTick - (visit.scoreTick + tick - visit.tick)) > 1) return false
    }
    return this.events.every(e => e.endTick <= measures.at(-1)!.endTick)
  }

  finish(): MidiSourceMap | null {
    if (this.textHash === undefined || !this.validTimeline()) return null
    for (const [tick, onset] of this.aliases) {
      if (!this.onsets.has(tick)) this.onsets.set(tick, onset)
    }
    this.events.sort((a, b) => a.startTick - b.startTick || a.id.localeCompare(b.id))
    return { version: 2, textHash: this.textHash, measures: this.measures, onsets: this.onsets, events: this.events }
  }
}

export function readMidiSourceMap(meta: Marker[]): MidiSourceMap | null {
  const reader = new MidiMapReader()
  try {
    for (const marker of meta) {
      if (marker.type !== 'marker' || !marker.text.startsWith(PREFIX)) continue
      if (!reader.accept(marker)) return null
    }
  } catch {
    return null
  }
  return reader.finish()
}

function findVisit(measures: MeasureVisit[], tick: number): MeasureVisit | null {
  let low = 0, high = measures.length
  while (low < high) {
    const mid = (low + high) >>> 1
    if (measures[mid]!.tick <= tick) low = mid + 1
    else high = mid
  }
  const visit = measures[low - 1]
  return visit && tick < visit.endTick ? visit : null
}

export function sourcePlaybackPosition(map: MidiSourceMap | null, tick: number, onsetTick: number, ppq: number) {
  const visit = map && Number.isFinite(tick) && tick >= 0 ? findVisit(map.measures, tick) : null
  const onset = visit ? map!.onsets.get(onsetTick) : undefined
  return {
    position: { tick: visit ? visit.scoreTick + tick - visit.tick : -1, onsetTick: onset?.scoreTick ?? -1, ppq },
    groupIndex: onset?.scoreGroup ?? -1,
  }
}

export async function playbackTextHash(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

export function sourceRangeSpans(text: string, ranges: SourceRange[]) {
  const lines = text.split('\n')
  const spans: Array<{ line: number; startColumn: number; endColumn: number }> = []
  let offset = 0
  for (const [line, content] of lines.entries()) {
    const length = content.endsWith('\r') ? content.length - 1 : content.length
    for (const range of ranges) {
      if (!integer(range.start) || !integer(range.end) || range.end > text.length || range.end <= range.start) continue
      const start = Math.max(offset, range.start), end = Math.min(offset + length, range.end)
      if (end > start) spans.push({ line, startColumn: start - offset, endColumn: end - offset })
    }
    offset += content.length + 1
  }
  return spans
}

/** Event intervals are indexed in performance time, including repeat occurrences. */
export class ActivePlaybackEvents {
  private starts: PlaybackEvent[]
  private ends: PlaybackEvent[]
  private active = new Map<string, PlaybackEvent>()
  private nextStart = 0
  private nextEnd = 0
  private previousTick = -1
  private highlight: PlaybackHighlight

  constructor(private readonly source: MidiSourceMap | null) {
    this.starts = source?.events ?? []
    this.ends = [...this.starts].sort((a, b) => a.endTick - b.endTick)
    this.highlight = emptyPlaybackHighlight(source?.textHash ?? null)
  }

  reset(): PlaybackHighlight {
    this.active.clear()
    this.nextStart = this.nextEnd = 0
    this.previousTick = -1
    this.highlight = emptyPlaybackHighlight(this.source?.textHash ?? null)
    return this.highlight
  }

  update(tick: number, seek = false): PlaybackHighlight {
    if (!Number.isFinite(tick) || tick < 0) return this.reset()
    const rebuild = seek || tick < this.previousTick || this.previousTick < 0
    let changed = rebuild
    const added: PlaybackEvent[] = []
    if (rebuild) {
      this.active.clear()
      this.nextStart = upperEventBound(this.starts, tick, 'startTick')
      this.nextEnd = upperEventBound(this.ends, tick, 'endTick')
      for (let index = 0; index < this.nextStart; index++) {
        const event = this.starts[index]!
        if (event.endTick > tick) {
          this.active.set(event.id, event)
          added.push(event)
        }
      }
    } else {
      while (this.nextEnd < this.ends.length && this.ends[this.nextEnd]!.endTick <= tick) {
        changed = this.active.delete(this.ends[this.nextEnd++]!.id) || changed
      }
      while (this.nextStart < this.starts.length && this.starts[this.nextStart]!.startTick <= tick) {
        const event = this.starts[this.nextStart++]!
        if (event.endTick > tick) {
          this.active.set(event.id, event)
          added.push(event)
          changed = true
        }
      }
    }
    this.previousTick = tick
    if (!changed) return this.highlight

    const unique = new Map<string, SourceRange>()
    for (const event of this.active.values()) {
      for (const range of event.ranges) unique.set(`${range.start}:${range.end}`, range)
    }
    const ranges = [...unique.values()].sort((a, b) => a.start - b.start || a.end - b.end)
    const candidates = added.flatMap((event) => event.ranges.map((range) => ({ event, range })))
    candidates.sort((a, b) => b.event.startTick - a.event.startTick
      || a.range.start - b.range.start || a.range.end - b.range.end
      || a.event.id.localeCompare(b.event.id))
    const focus = candidates[0]
    this.highlight = {
      ranges,
      textHash: this.source?.textHash ?? null,
      focusRange: focus ? { ...focus.range } : ranges.length ? this.highlight.focusRange : null,
      focusEventId: focus ? focus.event.id : ranges.length ? this.highlight.focusEventId : null,
    }
    return this.highlight
  }
}

function upperEventBound(events: PlaybackEvent[], tick: number, key: 'startTick' | 'endTick'): number {
  let low = 0, high = events.length
  while (low < high) {
    const mid = (low + high) >>> 1
    if (events[mid]![key] <= tick) low = mid + 1
    else high = mid
  }
  return low
}
