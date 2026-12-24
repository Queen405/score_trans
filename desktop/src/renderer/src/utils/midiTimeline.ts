import type { Midi } from '@tonejs/midi'
import { ActivePlaybackEvents, readMidiSourceMap, sourcePlaybackPosition } from './midiSourceMap'

interface Onset {
  time: number
  endTime: number
  tick: number
}

/** 谱面定位只跟踪最近一组起音。早先起音的延音仍由正文高亮单独跟踪。 */
function onsetAt(onsets: Onset[], time: number): number {
  let left = 0
  let right = onsets.length
  while (left < right) {
    const mid = (left + right) >>> 1
    if (onsets[mid]!.time <= time) left = mid + 1
    else right = mid
  }
  const onset = onsets[left - 1]
  return onset && time < onset.endTime ? onset.tick : -1
}

/** 将各轨的变速事件统一到原速秒数。每次换谱重新建立起音索引和活动音符集合。 */
export function createMidiTimeline(midi: Midi, expectedTextHash?: string) {
  const { header } = midi
  const notes = midi.tracks.flatMap((track, trackIndex) => track.notes.map(note => ({
    tick: note.ticks,
    time: note.time,
    duration: note.duration,
    name: note.name,
    velocity: note.velocity,
    trackIndex,
    channel: track.channel,
  }))).sort((a, b) => a.time - b.time)
  const onsets: Onset[] = []
  let duration = midi.duration
  for (const { tick, time, duration: length } of notes) {
    const endTime = time + length
    duration = Math.max(duration, endTime)
    const previous = onsets.at(-1)
    if (previous && previous.tick === tick) previous.endTime = Math.max(previous.endTime, endTime)
    else onsets.push({ tick, time, endTime })
  }

  const map = readMidiSourceMap(header.meta)
  const source = map && (!expectedTextHash || map.textHash === expectedTextHash)
    && onsets.every(onset => map.onsets.has(onset.tick)) ? map : null
  const events = new ActivePlaybackEvents(source)
  if (source) duration = Math.max(duration, header.ticksToSeconds(source.measures.at(-1)!.endTick))

  function at(time: number, seek: boolean) {
    const tick = header.secondsToTicks(time)
    const mapped = sourcePlaybackPosition(source, tick, onsetAt(onsets, time), header.ppq)
    return { ...mapped, highlight: events.update(tick, seek) }
  }

  return {
    notes, duration, ppq: header.ppq, bpm: header.tempos[0]?.bpm ?? 120,
    mapped: source !== null, at, reset: () => events.reset(),
  }
}
