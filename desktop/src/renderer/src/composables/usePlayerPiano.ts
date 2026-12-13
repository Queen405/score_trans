import { ref, shallowRef, watch } from 'vue'
import * as Tone from 'tone'
import { createPlayerOutputLimiter, disposePlayerOutputLimiter } from '../audio/playerOutputLimiter'
import { PIANO_BASE_URL, PIANO_SAMPLER_URLS } from '../utils/pianoSamples'
import {
  PLAYER_MAX_BOOST_DB,
  playerVolumeRatioToDb,
} from '../utils/playerVolume'

const PIANO_IDLE_MS = 120_000

function loadSampler(limiter: AudioWorkletNode, volumeDb: number): Promise<Tone.Sampler> {
  return new Promise((resolve, reject) => {
    let settled = false
    const sampler = new Tone.Sampler({
      urls: PIANO_SAMPLER_URLS,
      baseUrl: PIANO_BASE_URL,
      release: 0.2,
      volume: volumeDb,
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

/** 曲目卸载后短暂保留采样，重新加载会取消回收。暂停或停止仍属于已加载曲目。 */
export function usePlayerPiano(trackUnloaded: () => boolean) {
  const volume = ref(0) // dB, PLAYER_MAX_BOOST_DB = full, -Infinity = mute
  const piano = shallowRef<Tone.Sampler | null>(null)
  let pianoLoadPromise: Promise<Tone.Sampler> | null = null
  let outputLimiter: AudioWorkletNode | null = null
  let audioGeneration = 0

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
    return loadSampler(limiter, volume.value)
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
  function setVolumeDb(db: number): void {
    const nextVolume = Number.isFinite(db) ? Math.min(db, PLAYER_MAX_BOOST_DB) : -Infinity
    if (nextVolume !== volume.value) outputLimiter?.port.postMessage('reset-makeup')
    volume.value = nextVolume
    if (piano.value) piano.value.volume.value = volume.value
  }

  function setVolumeRatio(ratio: number): void {
    setVolumeDb(playerVolumeRatioToDb(ratio))
  }

  function release(): void {
    piano.value?.releaseAll()
  }

  function disposePiano(): void {
    ++audioGeneration
    pianoLoadPromise = null
    if (piano.value) {
      piano.value.dispose()
      piano.value = null
    }
    if (outputLimiter) disposePlayerOutputLimiter(outputLimiter)
    outputLimiter = null
  }

  watch(() => trackUnloaded() && piano.value !== null, (idle, _, onCleanup) => {
    if (!idle) return
    const timer = window.setTimeout(disposePiano, PIANO_IDLE_MS)
    onCleanup(() => window.clearTimeout(timer))
  })

  return { piano, ensurePiano, release, disposePiano, volume, setVolumeDb, setVolumeRatio }
}
