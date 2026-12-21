// Repeat the phrases so the preview also exercises vertical spacing in automatic layout.
const treble = [
  '\\mp (q1 q3 q5 q6 5) 3', 'q3 q2 q1 q2 3 5', '(q5 q3 q6 q5 3) 2', 'q1 q2 q3 q2 5 1',
  '\\mf q3 q5 q6 q7 5 3', '(q2 q3 q1 q2 3) 2', 'q3 q2 q1 q2 6 5', '(q2 q1 q2 q3 5) 1',
]
const bass = [
  'h1 h5 & h1, h5,', 'h3 h1 & h1, h5,', 'h5 h6 & h1, h5,', 'h1 h3 & h1, h5,',
  'h3 h6 & h1, h5,', 'h2 h1 & h1, h5,', 'h1 h2 & h1, h5,', 'h5 h1 & h5, h1,',
]
const verses = [
  ['晨 光 穿 过', '林 间 小 路', '清 风 吹 来', '花 的 芬 芳'],
  ['晚 霞 染 红', '远 处 山 岗', '星 光 落 在', '小 河 上 方'],
]
const english = [
  ['First light shines on', 'the path at dawn', 'a soft breeze stirs', 'the new spring leaves'],
  ['Red clouds drift by', 'the hills at dusk', 'and bright stars shine', 'on a still stream'],
]

export function layoutExample(en: boolean) {
  const [first, second] = en ? english : verses
  const bars = Array.from({ length: 28 }, (_, i) => i)
  const part = (notes: string[]) => bars.map(i => notes[i % notes.length]).join(' | ') + ' ||'
  const lyrics = bars.map(i => first[i % 4] + ' & ' + second[i % 4])
  return [
    '// @part 1 name="Piano"',
    '1=C 4/4',
    'tempo=96',
    part(treble),
    '/L: ' + lyrics.join(' | ') + '/',
    '// @part 2 name="Piano"',
    '1=C 4/4',
    part(bass),
  ].join('\n')
}
