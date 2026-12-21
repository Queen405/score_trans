/**
 * The bundled Salamander samples are a single soft velocity layer that peaks
 * around -20 dBFS, so the top of the slider adds makeup gain to reach a normal
 * listening level. The player separately limits peaks after summing the voices.
 */
export const PLAYER_MAX_BOOST_DB = 21

/** Sample-peak ceiling with headroom for reconstruction between samples. */
export const PLAYER_OUTPUT_CEILING_DB = -1.5

export function playerVolumeRatioToDb(ratio: number): number {
  if (!Number.isFinite(ratio) || ratio <= 0) return -Infinity
  return 20 * Math.log10(Math.min(1, ratio)) + PLAYER_MAX_BOOST_DB
}

export function playerVolumeDbToRatio(db: number): number {
  if (!Number.isFinite(db)) return 0
  const ratio = 10 ** ((db - PLAYER_MAX_BOOST_DB) / 20)
  return Math.max(0, Math.min(1, ratio))
}
