import { ref, computed, shallowRef, onUnmounted, watch, type Ref } from 'vue'
import * as Tone from 'tone'
import { Midi } from '@tonejs/midi'
import { createPlayerOutputLimiter, disposePlayerOutputLimiter } from '../audio/playerOutputLimiter'
import { PIANO_BASE_URL, PIANO_SAMPLER_URLS } from '../utils/pianoSamples'
import {
  PLAYER_MAX_BOOST_DB,
  playerVolumeRatioToDb,
} from '../utils/playerVolume'
import { authenticatedFetch } from '../api/client'
import { readMidiSourceMap, sourcePlaybackPosition, ActivePlaybackEvents, emptyPlaybackHighlight, type MidiSourceMap, type PlaybackHighlight } from '../utils/midiSourceMap'
import {
  normalizePlaybackRate,
  nominalSecondsToTransportTicks,
  scaledTransportBpm,
  toNominalSeconds,
  toPlaybackSeconds,
  transportTicksToNominalSeconds,
  type PlaybackRate,
} from '../utils/jianpuPlayback'

export interface PlayerNote {
  tick: number
  time: number
  duration: number
  midi: number
  name: string
  velocity: number
}

export interface PlayerNoteGroup {
  tick: number
  time: number
  duration: number
  endTime: number
  notes: PlayerNote[]
}

export interface UsePlayerOptions {
  /** MIDI file URL to load automatically */
  midiUrl?: Ref<string>
  defaultRate?: PlaybackRate
}

export function usePlayer(options: UsePlayerOptions = {}) {
  // ── State ──
  const isReady = ref(false)
  const isPlaying = ref(false)
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  const duration = ref(0)
  const currentTime = ref(0)
  const playbackPosition = ref({ tick: -1, onsetTick: -1, ppq: 480 })
  const sourceMapReady = ref(false)
  const intervalTrackingReady = ref(false)
  const playbackHighlight = ref<PlaybackHighlight>(emptyPlaybackHighlight())
  let sourceMap: MidiSourceMap | null = null
  let activeEvents = new ActivePlaybackEvents(null)
  let loadGeneration = 0
  let loadController: AbortController | null = null
  const rate = ref<PlaybackRate>(options.defaultRate ?? 1)
  const volume = ref(0) // dB, PLAYER_MAX_BOOST_DB = full, -Infinity = mute
  const loop = ref(false)
  const loopStart = ref(0)
  const loopEnd = ref(0)

  // Current note index for SVG highlighting
  const currentPlaybackGroupIndex = ref(-1)

  // ── Internal ──
  const piano = shallowRef<Tone.Sampler | null>(null)
  let pianoLoadPromise: Promise<Tone.Sampler> | null = null
  let outputLimiter: AudioWorkletNode | null = null
  let audioGeneration = 0
  const notes: PlayerNote[] = []
  const noteGroups: PlayerNoteGroup[] = []
  let midiData: Midi | null = null
  let animationId: number | null = null
  let scheduledIds: number[] = []
  let scheduleBpm = 120
  let nominalDuration = 0

  // ── Computed ──
  const progress = computed(() => {
    if (duration.value <= 0) return 0
    return Math.min(1, currentTime.value / duration.value)
  })

  const currentTimeFormatted = computed(() => formatTime(currentTime.value))
  const durationFormatted = computed(() => formatTime(duration.value))

  // AudioContext resume must remain inside the play-button user gesture.
  async function ensureAudioContext(): Promise<void> {
    if (Tone.context.state !== 'running') await Tone.start()
  }

  async function ensureOutputLimiter(generation: number): Promise<AudioWorkletNode> {
    if (!outputLimiter) {
      const limiter = await createPlayerOutputLimiter(Tone.getContext())
      if (generation !== audioGeneration) {
        disposePlayerOutputLimiter(limiter)
        throw new DOMException('Player disposed', 'AbortError')
      }
      outputLimiter = limiter
    }
    return outputLimiter
  }

  async function createPiano(generation: number): Promise<Tone.Sampler> {
    const limiter = await ensureOutputLimiter(generation)
    return new Promise((resolve, reject) => {
      let settled = false
      const sampler = new Tone.Sampler({
        urls: PIANO_SAMPLER_URLS,
        baseUrl: PIANO_BASE_URL,
        release: 0.2,
        volume: volume.value,
        onload: () => {
          if (settled) return
          settled = true
          resolve(sampler)
        },
        onerror: (cause) => {
          if (settled) return
          settled = true
          sampler.dispose()
          reject(cause)
        },
      }).connect(limiter)
    })
  }

  function ensurePiano(): Promise<Tone.Sampler> {
    if (piano.value) return Promise.resolve(piano.value)
    if (!pianoLoadPromise) {
      const generation = audioGeneration
      pianoLoadPromise = createPiano(generation).then((instance) => {
        if (generation !== audioGeneration) {
          instance.dispose()
          throw new DOMException('Player disposed', 'AbortError')
        }
        piano.value = instance
        return instance
      }).catch((cause: unknown) => {
        if (generation === audioGeneration) pianoLoadPromise = null
        throw cause
      })
    }
    return pianoLoadPromise
  }

  // ── Load MIDI ──
  async function loadMidi(url: string, expectedTextHash?: string): Promise<void> {
    const generation = ++loadGeneration
    loadController?.abort()
    const controller = new AbortController()
    loadController = controller
    stop()
    clearSchedule()
    sourceMap = null
    sourceMapReady.value = false
    intervalTrackingReady.value = false
    activeEvents = new ActivePlaybackEvents(null)
    isLoading.value = true
    error.value = null
    isReady.value = false
    currentPlaybackGroupIndex.value = -1
    activeEvents.reset()
    playbackHighlight.value = emptyPlaybackHighlight()
    playbackPosition.value = { tick: -1, onsetTick: -1, ppq: midiData?.header.ppq ?? 480 }
    notes.length = 0
    noteGroups.length = 0

    try {
      const [response] = await Promise.all([
        authenticatedFetch(url, { signal: controller.signal }),
        ensurePiano(),
      ])

      if (generation !== loadGeneration) return
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      const arrayBuffer = await response.arrayBuffer()

      if (generation !== loadGeneration) return
      midiData = new Midi(arrayBuffer)
      sourceMap = readMidiSourceMap(midiData.header.meta)
      if (expectedTextHash && sourceMap?.textHash !== expectedTextHash) sourceMap = null
      scheduleBpm = midiData.header.tempos[0]?.bpm ?? 120

      // Extract notes from all tracks.
      let maxEnd = 0
      for (const track of midiData.tracks) {
        for (const note of track.notes) {
          const n: PlayerNote = {
            tick: note.ticks,
            time: note.time,
            duration: note.duration,
            midi: note.midi,
            name: note.name,
            velocity: note.velocity,
          }
          notes.push(n)
          maxEnd = Math.max(maxEnd, note.time + note.duration)
        }
      }

      // Sort by time for highlighting
      notes.sort((a, b) => a.time - b.time)
      rebuildNoteGroups()
      if (sourceMap && noteGroups.some((g) => !sourceMap!.onsets.has(g.tick))) sourceMap = null
      sourceMapReady.value = sourceMap !== null
      intervalTrackingReady.value = sourceMap?.version === 2
      activeEvents = new ActivePlaybackEvents(sourceMap)

      nominalDuration = Math.max(maxEnd, midiData.duration, sourceMap ? midiData.header.ticksToSeconds(sourceMap.measures.at(-1)!.endTick) : 0)
      duration.value = toPlaybackSeconds(nominalDuration, rate.value)
      loopEnd.value = duration.value
      isReady.value = true

      Tone.getTransport().bpm.value = scaledTransportBpm(scheduleBpm, rate.value)
    } catch (e) {
      if (generation !== loadGeneration) return
      error.value = e instanceof Error ? e.message : String(e)
      isReady.value = false
    } finally {
      if (generation === loadGeneration) {
        isLoading.value = false
        loadController = null
      }
    }
  }

  // ── Schedule notes on Transport ──
  function scheduleNotes(): void {
    clearSchedule()
    if (!piano.value || notes.length === 0) return

    for (let i = 0; i < notes.length; i++) {
      const note = notes[i]
      const id = Tone.getTransport().schedule((time) => {
        piano.value!.triggerAttackRelease(
          note.name,
          note.duration / rate.value,
          time,
          note.velocity,
        )
      }, `${nominalSecondsToTransportTicks(
        note.time,
        scheduleBpm,
        Tone.getTransport().PPQ,
      )}i`)
      scheduledIds.push(id)
    }
  }

  function clearSchedule(): void {
    for (const id of scheduledIds) {
      Tone.getTransport().clear(id)
    }
    scheduledIds = []
  }

  // ── Playback controls ──
  async function play(): Promise<void> {
    if (!isReady.value) return
    await ensureAudioContext()

    const transport = Tone.getTransport()
    if (transport.state !== 'started') {
      // MIDI 库已经把完整 tempo map 换算为秒，再映射到固定 tick 时间轴。
      // 倍率只改变 tick 速率，因此播放中调速不会破坏谱面位置或曲内变速比例。
      scheduleNotes()
      transport.bpm.value = scaledTransportBpm(scheduleBpm, rate.value)
      transport.start()
    }
    isPlaying.value = true
    startPositionTracking()
  }

  function pause(): void {
    Tone.getTransport().pause()
    isPlaying.value = false
    stopPositionTracking()
  }

  function stop(): void {
    Tone.getTransport().stop()
    Tone.getTransport().position = 0
    piano.value?.releaseAll()
    isPlaying.value = false
    currentTime.value = 0
    currentPlaybackGroupIndex.value = -1
    activeEvents.reset()
    playbackHighlight.value = emptyPlaybackHighlight()
    playbackPosition.value = { tick: -1, onsetTick: -1, ppq: midiData?.header.ppq ?? 480 }
    stopPositionTracking()
  }

  function unload(): void {
    ++loadGeneration
    loadController?.abort()
    loadController = null
    sourceMap = null
    sourceMapReady.value = false
    intervalTrackingReady.value = false
    activeEvents = new ActivePlaybackEvents(null)
    isLoading.value = false
    stop()
    clearSchedule()
    midiData = null
    notes.length = 0
    noteGroups.length = 0
    nominalDuration = 0
    duration.value = 0
    isReady.value = false
    error.value = null
  }

  function seekTo(ratio: number): void {
    const nominalTarget = ratio * nominalDuration
    setNominalPosition(nominalTarget)
  }

  function seekToTime(seconds: number): void {
    const clamped = Math.max(0, Math.min(seconds, duration.value))
    setNominalPosition(toNominalSeconds(clamped, rate.value))
  }

  function setNominalPosition(nominalSeconds: number): void {
    const transport = Tone.getTransport()
    const clamped = Math.max(0, Math.min(nominalSeconds, nominalDuration))
    transport.ticks = nominalSecondsToTransportTicks(
      clamped,
      scheduleBpm,
      transport.PPQ,
    )
    currentTime.value = toPlaybackSeconds(clamped, rate.value)
    updateCurrentNoteIndex(clamped, true)
  }

  function nominalPosition(): number {
    const transport = Tone.getTransport()
    return transportTicksToNominalSeconds(
      transport.ticks,
      scheduleBpm,
      transport.PPQ,
    )
  }

  // ── Playback rate ──
  function setRate(value: number): void {
    const nextRate = normalizePlaybackRate(value)
    const position = nominalPosition()
    rate.value = nextRate
    Tone.getTransport().bpm.value = scaledTransportBpm(scheduleBpm, rate.value)
    if (nominalDuration > 0) {
      duration.value = toPlaybackSeconds(nominalDuration, rate.value)
      loopEnd.value = duration.value
      if (loop.value) Tone.getTransport().loopEnd = loopEnd.value
    }
    currentTime.value = toPlaybackSeconds(position, rate.value)
    updateCurrentNoteIndex(position)
  }

  // ── Volume ──
  function setVolumeDb(db: number): void {
    const nextVolume = Number.isFinite(db) ? Math.min(db, PLAYER_MAX_BOOST_DB) : -Infinity
    if (nextVolume !== volume.value) outputLimiter?.port.postMessage('reset-makeup')
    volume.value = nextVolume
    if (piano.value) piano.value.volume.value = volume.value
  }

  function setVolumeRatio(ratio: number): void {
    setVolumeDb(playerVolumeRatioToDb(ratio))
  }

  // ── Loop ──
  function setLoop(enabled: boolean): void {
    loop.value = enabled
    Tone.getTransport().loop = enabled
    if (enabled) {
      Tone.getTransport().loopStart = loopStart.value
      Tone.getTransport().loopEnd = loopEnd.value
    }
  }

  function setLoopRegion(start: number, end: number): void {
    loopStart.value = start
    loopEnd.value = end
    if (loop.value) {
      Tone.getTransport().loopStart = start
      Tone.getTransport().loopEnd = end
    }
  }

  // ── Position tracking ──
  function startPositionTracking(): void {
    stopPositionTracking()
    const tick = () => {
      if (Tone.getTransport().state === 'started') {
        const nominalTime = nominalPosition()
        currentTime.value = toPlaybackSeconds(nominalTime, rate.value)
        updateCurrentNoteIndex(nominalTime)

        // Auto-stop at end (when not looping)
        if (!loop.value && nominalTime >= nominalDuration) {
          stop()
          return
        }
        animationId = requestAnimationFrame(tick)
      }
    }
    animationId = requestAnimationFrame(tick)
  }

  function stopPositionTracking(): void {
    if (animationId !== null) {
      cancelAnimationFrame(animationId)
      animationId = null
    }
  }

  function updateCurrentNoteIndex(time: number, seek = false): void {
    // Primary onset for SVG navigation; text uses all active event intervals below.
    let idx = -1
    const epsilon = 0
    for (let i = noteGroups.length - 1; i >= 0; i--) {
      const group = noteGroups[i]
      if (time + epsilon >= group.time && time < group.endTime + epsilon) {
        idx = i
        break
      }
      if (group.time < time) break
    }
    const mapped = sourcePlaybackPosition(
      sourceMap,
      midiData?.header.secondsToTicks(time) ?? -1,
      idx >= 0 ? noteGroups[idx]!.tick : -1,
      midiData?.header.ppq ?? 480,
    )
    currentPlaybackGroupIndex.value = mapped.groupIndex
    playbackPosition.value = mapped.position
    playbackHighlight.value = activeEvents.update(
      midiData?.header.secondsToTicks(time) ?? -1, seek,
    )
  }

  function rebuildNoteGroups(): void {
    noteGroups.length = 0

    for (const note of notes) {
      const endTime = note.time + note.duration
      const previous = noteGroups[noteGroups.length - 1]
      if (previous && previous.tick === note.tick) {
        previous.notes.push(note)
        previous.endTime = Math.max(previous.endTime, endTime)
        previous.duration = previous.endTime - previous.time
        continue
      }

      noteGroups.push({
        tick: note.tick,
        time: note.time,
        duration: note.duration,
        endTime,
        notes: [note],
      })
    }
  }

  // ── Watch URL changes ──
  if (options.midiUrl) {
    watch(options.midiUrl, (url) => {
      if (url) {
        stop()
        void loadMidi(url)
      }
    }, { immediate: true })
  }

  // ── Cleanup ──
  function dispose(): void {
    unload()
    ++audioGeneration
    pianoLoadPromise = null
    if (piano.value) {
      piano.value.dispose()
      piano.value = null
    }
    if (outputLimiter) disposePlayerOutputLimiter(outputLimiter)
    outputLimiter = null
    midiData = null
    notes.length = 0
    noteGroups.length = 0
    isReady.value = false
  }

  onUnmounted(() => {
    dispose()
  })

  return {
    // State
    isReady: readonlyRef(isReady),
    isPlaying: readonlyRef(isPlaying),
    isLoading: readonlyRef(isLoading),
    error: readonlyRef(error),
    duration: readonlyRef(duration),
    currentTime: readonlyRef(currentTime),
    progress,
    rate: readonlyRef(rate),
    volume: readonlyRef(volume),
    loop: readonlyRef(loop),
    currentPlaybackGroupIndex: readonlyRef(currentPlaybackGroupIndex),
    playbackPosition: readonlyRef(playbackPosition),
    playbackHighlight: readonlyRef(playbackHighlight),
    sourceMapReady: readonlyRef(sourceMapReady),
    intervalTrackingReady: readonlyRef(intervalTrackingReady),
    currentTimeFormatted,
    durationFormatted,
    notes,
    noteGroups,

    // Actions
    loadMidi,
    play,
    pause,
    stop,
    unload,
    seekTo,
    seekToTime,
    setRate,
    setVolumeDb,
    setVolumeRatio,
    setLoop,
    setLoopRegion,
    dispose,
  }
}

function readonlyRef<T>(ref: Ref<T>): Readonly<Ref<T>> {
  return ref as Readonly<Ref<T>>
}

function formatTime(seconds: number): string {
  if (!isFinite(seconds) || seconds < 0) return '0:00'
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}
