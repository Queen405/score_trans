export interface PlayerLoadSource {
  midiFileId?: string
  musicxmlFileIds?: readonly string[]
  jianpuText?: string
}

/** The effective playback source, including the fallback for a cached MIDI. */
export function buildPlayerLoadId(source: PlayerLoadSource): string {
  const text = source.jianpuText?.trim() ? source.jianpuText : ''
  return JSON.stringify([
    source.midiFileId ?? '',
    text,
    text ? [] : source.musicxmlFileIds ?? [],
  ])
}
