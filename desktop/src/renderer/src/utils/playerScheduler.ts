import * as Tone from 'tone'
import type { createMidiTimeline } from './midiTimeline'
import { nominalSecondsToTransportTicks, type PlaybackRate } from './jianpuPlayback'

interface PlayerSchedulerOptions {
  getTimeline: () => ReturnType<typeof createMidiTimeline> | null
  pianoFor: (key: string) => Tone.Sampler | null
  getRate: () => PlaybackRate
  scheduleBpm: () => number
}

function noteVoiceKey(note: { trackIndex: number; channel: number }): string {
  return `${note.trackIndex}:${note.channel}`
}

/** 只负责 Transport 事件登记与清理，不持有播放器界面状态。 */
export function createPlayerScheduler(options: PlayerSchedulerOptions) {
  let scheduledIds: number[] = []

  function clearSchedule(): void {
    for (const id of scheduledIds) Tone.getTransport().clear(id)
    scheduledIds = []
  }

  function scheduleNotes(): void {
    clearSchedule()
    const timeline = options.getTimeline()
    if (!timeline) return
    for (const note of timeline.notes) {
      const sampler = options.pianoFor(noteVoiceKey(note))
      if (!sampler) continue
      const id = Tone.getTransport().schedule((time) => {
        sampler.triggerAttackRelease(
          note.name,
          note.duration / options.getRate(),
          time,
          note.velocity,
        )
      }, `${nominalSecondsToTransportTicks(
        note.time,
        options.scheduleBpm(),
        Tone.getTransport().PPQ,
      )}i`)
      scheduledIds.push(id)
    }
  }

  return { scheduleNotes, clearSchedule }
}
