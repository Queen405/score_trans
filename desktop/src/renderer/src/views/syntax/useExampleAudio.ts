import { onUnmounted, ref } from 'vue'
import { Midi } from '@tonejs/midi'
import { fetchFileBlob, requireData } from '../../api/client'
import { exportApi } from '../../api/export'
import { readMidiSourceMap } from '../../utils/midiSourceMap'
import { loadPlayerVolume } from '../../utils/playerPreferences'

async function loadClip(source: string) {
  const file = await requireData(exportApi.exportMidiText({
    jianpu_text: source, filename: 'example.mid', playback_preview: true,
  }))
  const blob = await requireData(fetchFileBlob(file.file_id))
  const midi = new Midi(await blob.arrayBuffer())
  const markers = readMidiSourceMap(midi.header.meta)
  const groups = Array.from(markers?.onsets ?? [], ([tick, onset]) => ({
    time: midi.header.ticksToSeconds(tick),
    group: onset.scoreGroup,
  })).sort((a, b) => a.time - b.time)
  const notes = midi.tracks.flatMap(track => track.notes.map(
    ({ midi, time, duration, velocity }) => ({ pitch: midi, time, duration, velocity }),
  ))
  return { groups, notes, duration: midi.duration }
}

// The catalog is finite. Only materialize MIDI for examples the user plays.
const clips = new Map<string, ReturnType<typeof loadClip>>()
function clipFor(source: string) {
  let clip = clips.get(source)
  if (!clip) {
    clip = loadClip(source).catch(error => {
      clips.delete(source)
      throw error
    })
    clips.set(source, clip)
  }
  return clip
}

export function useExampleAudio(onError: () => void) {
  const state = ref<'idle' | 'loading' | 'playing'>('idle')
  const group = ref(-1)
  // Isolate the short examples from the workbench's shared Tone transport and loop.
  let audio: AudioContext | undefined
  let output: GainNode | undefined
  let voices: OscillatorNode[] = []
  let frame = 0
  let generation = 0

  function stop() {
    generation++
    cancelAnimationFrame(frame)
    for (const voice of voices) voice.stop()
    voices = []
    output?.disconnect()
    output = undefined
    group.value = -1
    state.value = 'idle'
  }

  async function toggle(source: string) {
    if (state.value !== 'idle') return stop()
    state.value = 'loading'
    const id = ++generation
    try {
      audio ??= new AudioContext()
      const ctx = audio
      const [clip] = await Promise.all([clipFor(source), ctx.resume()])
      if (id !== generation) return
      output = ctx.createGain()
      output.gain.value = 0.24 * loadPlayerVolume()
      output.connect(ctx.destination)
      const start = ctx.currentTime + 0.04
      for (const note of clip.notes) {
        const attack = start + note.time
        const end = attack + Math.max(0.01, note.duration)
        const oscillator = ctx.createOscillator()
        const envelope = ctx.createGain()
        oscillator.type = 'triangle'
        oscillator.frequency.value = 440 * 2 ** ((note.pitch - 69) / 12)
        oscillator.connect(envelope)
        envelope.connect(output)
        envelope.gain.setValueAtTime(0, attack)
        envelope.gain.linearRampToValueAtTime(note.velocity, attack + 0.006)
        envelope.gain.exponentialRampToValueAtTime(Math.max(0.001, note.velocity * Math.exp(-note.duration)), end)
        envelope.gain.exponentialRampToValueAtTime(0.0001, end + 0.12)
        oscillator.start(attack)
        oscillator.stop(end + 0.14)
        voices.push(oscillator)
      }
      state.value = 'playing'
      let cursor = 0
      function track() {
        if (id !== generation) return
        const elapsed = ctx.currentTime - start
        while (cursor < clip.groups.length && clip.groups[cursor].time <= elapsed) {
          group.value = clip.groups[cursor++].group
        }
        if (elapsed >= clip.duration + 0.14) stop()
        else frame = requestAnimationFrame(track)
      }
      track()
    } catch {
      if (id !== generation) return
      stop()
      onError()
    }
  }

  onUnmounted(() => {
    stop()
    void audio?.close()
  })
  return { state, group, toggle, stop }
}
