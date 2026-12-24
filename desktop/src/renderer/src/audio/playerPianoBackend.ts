import * as Tone from 'tone'
import { createPlayerOutputLimiter, disposePlayerOutputLimiter } from '../audio/playerOutputLimiter'
import { PIANO_BASE_URL, PIANO_SAMPLER_URLS } from '../utils/pianoSamples'

interface PlayerPianoBackendOptions {
  getGeneration: () => number
  getVolume: () => number
}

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

/** 输出限制器与采样创建生命周期；voice 池只负责区分 MIDI 轨和通道。 */
class PlayerPianoBackend {
  private outputLimiter: AudioWorkletNode | null = null

  constructor(private readonly options: PlayerPianoBackendOptions) {}

  private async ensureOutputLimiter(generation: number): Promise<AudioWorkletNode> {
    if (!this.outputLimiter) {
      const limiter = await createPlayerOutputLimiter(Tone.getContext())
      if (generation !== this.options.getGeneration()) {
        disposePlayerOutputLimiter(limiter)
        throw new DOMException('Player disposed', 'AbortError')
      }
      this.outputLimiter = limiter
    }
    return this.outputLimiter
  }

  createPiano = async (generation: number): Promise<Tone.Sampler> => {
    const limiter = await this.ensureOutputLimiter(generation)
    return loadSampler(limiter, this.options.getVolume())
  }

  resetMakeup(): void {
    this.outputLimiter?.port.postMessage('reset-makeup')
  }

  dispose(): void {
    if (this.outputLimiter) disposePlayerOutputLimiter(this.outputLimiter)
    this.outputLimiter = null
  }
}

export function createPlayerPianoBackend(options: PlayerPianoBackendOptions): PlayerPianoBackend {
  return new PlayerPianoBackend(options)
}
