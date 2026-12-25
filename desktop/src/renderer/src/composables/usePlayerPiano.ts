import { ref, shallowRef, watch } from 'vue'
import * as Tone from 'tone'
import { createPlayerPianoBackend } from '../audio/playerPianoBackend'
import { createPlayerVoicePool } from '../audio/playerVoices'
import {
  PLAYER_MAX_BOOST_DB,
  playerVolumeRatioToDb,
} from '../utils/playerVolume'

const PIANO_IDLE_MS = 120_000

/** 曲目卸载后短暂保留采样，重新加载会取消回收。暂停或停止仍属于已加载曲目。 */
export function usePlayerPiano(trackUnloaded: () => boolean) {
  const volume = ref(0) // dB, PLAYER_MAX_BOOST_DB = full, -Infinity = mute
  const piano = shallowRef<Tone.Sampler | null>(null)
  let pianoLoadPromise: Promise<Tone.Sampler> | null = null
  let audioGeneration = 0
  const backend = createPlayerPianoBackend({
    getGeneration: () => audioGeneration,
    getVolume: () => volume.value,
  })
  const voicePool = createPlayerVoicePool({
    createPiano: backend.createPiano,
    ensurePiano,
    getPiano: () => piano.value,
    getGeneration: () => audioGeneration,
  })

  function ensurePiano(): Promise<Tone.Sampler> {
    if (piano.value) return Promise.resolve(piano.value)
    if (!pianoLoadPromise) {
      const generation = audioGeneration
      pianoLoadPromise = backend.createPiano(generation).then((instance) => {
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
    if (nextVolume !== volume.value) backend.resetMakeup()
    volume.value = nextVolume
    voicePool.setVolume(volume.value)
  }

  function setVolumeRatio(ratio: number): void {
    setVolumeDb(playerVolumeRatioToDb(ratio))
  }

  function release(): void {
    voicePool.release()
  }

  function disposePiano(): void {
    ++audioGeneration
    pianoLoadPromise = null
    if (piano.value) {
      piano.value.dispose()
      piano.value = null
    }
    voicePool.dispose()
    backend.dispose()
  }

  watch(() => trackUnloaded() && piano.value !== null, (idle, _, onCleanup) => {
    if (!idle) return
    const timer = window.setTimeout(disposePiano, PIANO_IDLE_MS)
    onCleanup(() => window.clearTimeout(timer))
  })

  return {
    piano, ensurePiano, ensurePianoVoices: keys => voicePool.ensurePianoVoices(keys),
    pianoFor: key => voicePool.pianoFor(key), release, disposePiano,
    volume, setVolumeDb, setVolumeRatio,
  }
}
