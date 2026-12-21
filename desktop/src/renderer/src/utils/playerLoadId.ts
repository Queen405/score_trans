export interface PlayerLoadSource {
  musicxmlFileIds?: readonly string[]
  jianpuText?: string
}

/** 简谱正文存在时跨页共用同一播放源，只有正文为空才使用 MusicXML 文件列表。 */
export function buildPlayerLoadId(source: PlayerLoadSource): string {
  const text = source.jianpuText?.trim() ? source.jianpuText : ''
  return JSON.stringify([
    text,
    text ? [] : source.musicxmlFileIds ?? [],
  ])
}
