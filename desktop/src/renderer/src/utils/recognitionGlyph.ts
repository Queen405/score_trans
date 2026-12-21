import { shapeVariantText } from './shapeDescriptor'

// 五线谱叠加层和纠错候选共用 Bravura 字形，避免同一个形状在两个位置看起来不同。
const SMUFL_CODEPOINTS: Record<string, number> = {
  ACCENT: 0xE4A0,
  AUGMENTATION_DOT: 0xE044,
  BOW_DOWN: 0xE610,
  BOW_UP: 0xE612,
  BREVE_REST: 0xE4E2,
  C_CLEF: 0xE05C,
  COMMON_TIME: 0xE08A,
  CUT_TIME: 0xE08B,
  DOUBLE_FLAT: 0xE264,
  DOUBLE_SHARP: 0xE263,
  EIGHTH_REST: 0xE4E6,
  FERMATA: 0xE4C0,
  FERMATA_BELOW: 0xE4C1,
  FLAT: 0xE260,
  F_CLEF: 0xE062,
  G_CLEF: 0xE050,
  HALF_REST: 0xE4E4,
  KEY_CANCEL: 0xE261,
  LONG_REST: 0xE4E1,
  MARCATO: 0xE4AC,
  MARCATO_BELOW: 0xE4AD,
  NATURAL: 0xE261,
  NOTEHEAD_BLACK: 0xE0A4,
  NOTEHEAD_BLACK_SMALL: 0xE0A4,
  NOTEHEAD_CIRCLE_X: 0xE0B3,
  NOTEHEAD_CIRCLE_X_VOID: 0xE0B2,
  NOTEHEAD_CROSS: 0xE0A9,
  NOTEHEAD_CROSS_VOID: 0xE0A8,
  NOTEHEAD_DIAMOND_FILLED: 0xE0DB,
  NOTEHEAD_DIAMOND_VOID: 0xE0D9,
  NOTEHEAD_TRIANGLE_DOWN_FILLED: 0xE0C7,
  NOTEHEAD_TRIANGLE_DOWN_VOID: 0xE0C5,
  NOTEHEAD_VOID: 0xE0A3,
  NOTEHEAD_VOID_SMALL: 0xE0A3,
  WHOLE_NOTE: 0xE0A2,
  WHOLE_NOTE_SMALL: 0xE0A2,
  ONE_16TH_REST: 0xE4E7,
  ONE_32ND_REST: 0xE4E8,
  ONE_64TH_REST: 0xE4E9,
  ONE_128TH_REST: 0xE4EA,
  PERCUSSION_CLEF: 0xE069,
  QUARTER_REST: 0xE4E5,
  SIXTEENTH_REST: 0xE4E7,
  THIRTY_SECOND_REST: 0xE4E8,
  SIXTY_FOURTH_REST: 0xE4E9,
  SHARP: 0xE262,
  STACCATISSIMO: 0xE4A6,
  STACCATISSIMO_BELOW: 0xE4A7,
  STACCATO: 0xE4A2,
  TENUTO: 0xE4A4,
  WHOLE_REST: 0xE4E3,
}

const symbols = new Map<string, string>([
  ['ARPEGGIATO', 'arp.'], ['BREATH_MARK', ','],
  ['CAESURA', '//'], ['CRESCENDO', '<'], ['DIMINUENDO', '>'], ['PEDAL_MARK', 'Ped.'],
  ['PEDAL_UP_MARK', '✱'], ['STACCATO_BELOW', '·'], ['TR', '𝆔'],
])

const variants: [RegExp, string][] = [
  [/G_CLEF/, '𝄞'], [/F_CLEF/, '𝄢'], [/C_CLEF/, '𝄡'], [/PERCUSSION_CLEF/, '𝄥'],
  [/MARCATO|ACCENT/, '›'], [/TENUTO/, '—'], [/FERMATA/, '𝄐'], [/MORDENT/, '𝆔'],
  [/TURN/, '𝆗'], [/SLUR|TIE/, '⌒'], [/AUGMENTATION_DOT/, '·'],
]

export function smuflCharacter(shape: string): string {
  const point = SMUFL_CODEPOINTS[shape]
  return typeof point === 'number' ? String.fromCodePoint(point) : ''
}

export function symbolText(shape: string): string {
  const key = /^KEY_(SHARP|FLAT)_([1-7])$/.exec(shape)
  if (key) return (key[1] === 'SHARP' ? '♯' : '♭').repeat(Number(key[2]))
  if (shape.startsWith('PLUCK_')) return shape.slice(-1).toLowerCase()
  const fixed = symbols.get(shape)
  if (fixed) return fixed
  const label = shapeVariantText(shape)
  if (label) return label
  return variants.find(([pattern]) => pattern.test(shape))?.[1] ?? '♪'
}
