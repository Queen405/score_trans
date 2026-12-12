import { ref, shallowRef } from 'vue'
import * as Tone from 'tone'
import { createPlayerOutputLimiter, disposePlayerOutputLimiter } from '../audio/playerOutputLimiter'
import { PIANO_BASE_URL, PIANO_SAMPLER_URLS } from '../utils/pianoSamples'
import {
  PLAYER_MAX_BOOST_DB,
  playerVolumeRatioToDb,
} from '../utils/playerVolume'

/** 采样钢琴和限幅器共享加载周期。切换乐谱可复用音色，销毁播放器才释放音频节点。 */
export function usePlayerPiano() {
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

  return { piano, ensurePiano, release, disposePiano, volume, setVolumeDb, setVolumeRatio }
}
