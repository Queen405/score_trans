import * as Tone from 'tone'

interface PlayerVoicePoolOptions {
  createPiano: (generation: number) => Promise<Tone.Sampler>
  ensurePiano: () => Promise<Tone.Sampler>
  getPiano: () => Tone.Sampler | null
  getGeneration: () => number
}

/** 每个 MIDI 轨/通道独立持有采样，音量、释放与销毁仍统一协调。 */
class PlayerVoicePool {
  private readonly voices = new Map<string, Tone.Sampler>()
  private readonly pending = new Map<string, Promise<Tone.Sampler>>()
  private primaryVoiceKey: string | null = null

  constructor(private readonly options: PlayerVoicePoolOptions) {}

  private ensureVoice(key: string): Promise<Tone.Sampler> {
    const existing = this.voices.get(key)
    if (existing) return Promise.resolve(existing)
    const pendingVoice = this.pending.get(key)
    if (pendingVoice) return pendingVoice
    const generation = this.options.getGeneration()
    const promise = this.options.createPiano(generation).then((instance) => {
      if (generation !== this.options.getGeneration()) {
        instance.dispose()
        throw new DOMException('Player disposed', 'AbortError')
      }
      this.voices.set(key, instance)
      this.pending.delete(key)
      return instance
    }).catch((cause: unknown) => {
      this.pending.delete(key)
      throw cause
    })
    this.pending.set(key, promise)
    return promise
  }

  async ensurePianoVoices(keys: string[]): Promise<void> {
    const unique = [...new Set(keys)]
    if (!unique.length) {
      this.primaryVoiceKey = null
      await this.options.ensurePiano()
      return
    }
    this.primaryVoiceKey = unique[0]!
    await Promise.all([
      this.options.ensurePiano(),
      ...unique.slice(1).map(key => this.ensureVoice(key)),
    ])
  }

  pianoFor(key: string): Tone.Sampler | null {
    if (key === this.primaryVoiceKey) return this.options.getPiano()
    return this.voices.get(key) ?? this.options.getPiano()
  }

  release(): void {
    this.options.getPiano()?.releaseAll()
    for (const sampler of this.voices.values()) sampler.releaseAll()
  }

  setVolume(volume: number): void {
    const primary = this.options.getPiano()
    if (primary) primary.volume.value = volume
    for (const sampler of this.voices.values()) sampler.volume.value = volume
  }

  dispose(): void {
    this.pending.clear()
    for (const sampler of this.voices.values()) sampler.dispose()
    this.voices.clear()
    this.primaryVoiceKey = null
  }
}

export function createPlayerVoicePool(options: PlayerVoicePoolOptions): PlayerVoicePool {
  return new PlayerVoicePool(options)
}
