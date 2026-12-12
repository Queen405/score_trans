import { ref, computed, onUnmounted, watch, type Ref } from 'vue'
import * as Tone from 'tone'
import { Midi } from '@tonejs/midi'
import { usePlayerPiano } from './usePlayerPiano'
import { createMidiTimeline } from '../utils/midiTimeline'
import { authenticatedFetch } from '../api/client'
import { emptyPlaybackHighlight, type PlaybackHighlight } from '../utils/midiSourceMap'
import {
  normalizePlaybackRate,
  nominalSecondsToTransportTicks,
  scaledTransportBpm,
  toNominalSeconds,
  toPlaybackSeconds,
  transportTicksToNominalSeconds,
  type PlaybackRate,
} from '../utils/jianpuPlayback'

export interface UsePlayerOptions {
  /** MIDI file URL to load automatically */
  midiUrl?: Ref<string>
  defaultRate?: PlaybackRate
}

export function usePlayer(options: UsePlayerOptions = {}) {
  const isReady = ref(false)
  const isPlaying = ref(false)
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  const duration = ref(0)
  const currentTime = ref(0)
  const playbackPosition = ref({ tick: -1, onsetTick: -1, ppq: 480 })
  const sourceMapReady = ref(false)
  const playbackHighlight = ref<PlaybackHighlight>(emptyPlaybackHighlight())
  let timeline: ReturnType<typeof createMidiTimeline> | null = null
  let loadGeneration = 0
  let loadController: AbortController | null = null
  const rate = ref<PlaybackRate>(options.defaultRate ?? 1)
  const { piano, ensurePiano, release, disposePiano, volume, setVolumeDb, setVolumeRatio } = usePlayerPiano()
  const loop = ref(false)
  const loopStart = ref(0)
  const loopEnd = ref(0)

  const currentPlaybackGroupIndex = ref(-1)

  let animationId: number | null = null
  let scheduledIds: number[] = []
  const scheduleBpm = () => timeline?.bpm ?? 120
  const nominalDuration = () => timeline?.duration ?? 0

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

  async function loadMidi(url: string, expectedTextHash?: string): Promise<void> {
    const generation = ++loadGeneration
    loadController?.abort()
    const controller = new AbortController()
    loadController = controller
    clearTrack()
    isLoading.value = true

    try {
      const [response] = await Promise.all([
        authenticatedFetch(url, { signal: controller.signal }),
        ensurePiano(),
      ])

      if (generation !== loadGeneration) return
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      const arrayBuffer = await response.arrayBuffer()

      if (generation !== loadGeneration) return
      timeline = createMidiTimeline(new Midi(arrayBuffer), expectedTextHash)
      sourceMapReady.value = timeline.mapped
      duration.value = toPlaybackSeconds(nominalDuration(), rate.value)
      loopEnd.value = duration.value
      isReady.value = true

      Tone.getTransport().bpm.value = scaledTransportBpm(scheduleBpm(), rate.value)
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

  function scheduleNotes(): void {
    clearSchedule()
    const sampler = piano.value
    if (!sampler || !timeline) return

    for (const note of timeline.notes) {
      const id = Tone.getTransport().schedule((time) => {
        sampler.triggerAttackRelease(
          note.name,
          note.duration / rate.value,
          time,
          note.velocity,
        )
      }, `${nominalSecondsToTransportTicks(
        note.time,
        scheduleBpm(),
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

  async function play(): Promise<void> {
    if (!isReady.value) return
    const generation = loadGeneration
    await ensureAudioContext()
    if (generation !== loadGeneration) return

    const transport = Tone.getTransport()
    if (transport.state !== 'started') {
      // MIDI 库已经把完整 tempo map 换算为秒，再映射到固定 tick 时间轴。
      // 倍率只改变 tick 速率，因此播放中调速不会破坏谱面位置或曲内变速比例。
      scheduleNotes()
      transport.bpm.value = scaledTransportBpm(scheduleBpm(), rate.value)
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
    release()
    isPlaying.value = false
    currentTime.value = 0
    currentPlaybackGroupIndex.value = -1
    timeline?.reset()
    playbackHighlight.value = emptyPlaybackHighlight()
    playbackPosition.value = { tick: -1, onsetTick: -1, ppq: timeline?.ppq ?? 480 }
    stopPositionTracking()
  }

  function unload(): void {
    ++loadGeneration
    loadController?.abort()
    loadController = null
    isLoading.value = false
    clearTrack()
  }

  function clearTrack(): void {
    stop()
    clearSchedule()
    timeline = null
    sourceMapReady.value = false
    duration.value = 0
    isReady.value = false
    error.value = null
  }

  function seekTo(ratio: number): void {
    const nominalTarget = ratio * nominalDuration()
    setNominalPosition(nominalTarget)
  }

  function seekToTime(seconds: number): void {
    const clamped = Math.max(0, Math.min(seconds, duration.value))
    setNominalPosition(toNominalSeconds(clamped, rate.value))
  }

  function setNominalPosition(nominalSeconds: number): void {
    const transport = Tone.getTransport()
    const clamped = Math.max(0, Math.min(nominalSeconds, nominalDuration()))
    transport.ticks = nominalSecondsToTransportTicks(
      clamped,
      scheduleBpm(),
      transport.PPQ,
    )
    currentTime.value = toPlaybackSeconds(clamped, rate.value)
    updateCurrentNoteIndex(clamped, true)
  }

  function nominalPosition(): number {
    const transport = Tone.getTransport()
    return transportTicksToNominalSeconds(
      transport.ticks,
      scheduleBpm(),
      transport.PPQ,
    )
  }

  function setRate(value: number): void {
    const nextRate = normalizePlaybackRate(value)
    const position = nominalPosition()
    rate.value = nextRate
    Tone.getTransport().bpm.value = scaledTransportBpm(scheduleBpm(), rate.value)
    if (nominalDuration() > 0) {
      duration.value = toPlaybackSeconds(nominalDuration(), rate.value)
      loopEnd.value = duration.value
      if (loop.value) Tone.getTransport().loopEnd = loopEnd.value
    }
    currentTime.value = toPlaybackSeconds(position, rate.value)
    updateCurrentNoteIndex(position)
  }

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

  function startPositionTracking(): void {
    stopPositionTracking()
    const tick = () => {
      if (Tone.getTransport().state === 'started') {
        const nominalTime = nominalPosition()
        currentTime.value = toPlaybackSeconds(nominalTime, rate.value)
        updateCurrentNoteIndex(nominalTime)

        // Auto-stop at end (when not looping)
        if (!loop.value && nominalTime >= nominalDuration()) {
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
    if (!timeline) return
    const { groupIndex, position, highlight } = timeline.at(time, seek)
    currentPlaybackGroupIndex.value = groupIndex
    playbackPosition.value = position
    playbackHighlight.value = highlight
  }

  if (options.midiUrl) {
    watch(options.midiUrl, (url) => {
      if (url) {
        void loadMidi(url)
      }
    }, { immediate: true })
  }

  function dispose(): void {
    unload()
    disposePiano()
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
    currentTimeFormatted,
    durationFormatted,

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
