import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import ts from 'typescript'

function compile(source) {
  return ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText
}

function moduleUrl(javascript) {
  return `data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`
}

// Inline the relative import graph so each module can be loaded as a data: URL.
const inlinedByPath = new Map()

async function inlineModule(relativePath) {
  const url = new URL(relativePath, import.meta.url)
  const cached = inlinedByPath.get(url.href)
  if (cached) return cached
  let source = await readFile(url, 'utf8')
  const specifiers = new Set(
    Array.from(source.matchAll(/from '(\.[^']+)'/g), (match) => match[1]),
  )
  for (const specifier of specifiers) {
    const dependency = await inlineModule(new URL(`${specifier}.ts`, url).href)
    source = source.replaceAll(`from '${specifier}'`, `from '${dependency}'`)
  }
  const inlined = moduleUrl(compile(source))
  inlinedByPath.set(url.href, inlined)
  return inlined
}

async function loadModule(relativePath) {
  return import(await inlineModule(relativePath))
}

const {
  PLAYBACK_RATES,
  findJianpuNoteSpans,
  isPlayableToken,
  nominalSecondsToTransportTicks,
  scaledTransportBpm,
  toNominalSeconds,
  toPlaybackSeconds,
  transportTicksToNominalSeconds,
} = await loadModule(
  '../src/renderer/src/utils/jianpuPlayback.ts',
)
const { transposeOctave } = await loadModule('../src/renderer/src/utils/jianpuTranspose.ts')
const { tokenizeJianpuLine } = await loadModule('../src/renderer/src/utils/jianpuSyntax.ts')

const tokensOf = (text) => findJianpuNoteSpans(text).map((span) => span.token)
const highlightTypeOf = (token) =>
  tokenizeJianpuLine(token)
    .map((span) => span.type)
    .join(',')

test('exact fractions keep highlighting, octave transposition, and onset groups in sync', () => {
  assert.equal(highlightTypeOf('2/3$3$'), 'tuplet')
  assert.equal(highlightTypeOf('1/6$0$'), 'tuplet')
  assert.equal(transposeOctave('2/3$3$ 17/27$q2 3$', 1), "2/3$3'$ 17/27$q2' 3'$")
  const score = '1=C\n4/4\n2/3$\\p ^.q1 ^1q2$ 3 & 2/3$0$ 4 |'
  const spans = findJianpuNoteSpans(score)
  assert.deepEqual(spans.map(({ token, index }) => [token, index]), [
    ['q1', 0], ['q2', 1], ['3', 2], ['4', 2],
  ])
  assert.ok(spans.every(({ token, startColumn, endColumn }) =>
    score.split('\n')[2].slice(startColumn, endColumn) === token))
  assert.deepEqual(tokensOf('1=C\n4/4\n$123$ |\n/L: 1/3$0$ 1/3${la}$/'), ['1', '2', '3'])
  assert.equal(transposeOctave('2/3$3$ |\n/L: 1/3$0$\n  1/3${la1}$/', 1),
    "2/3$3'$ |\n/L: 1/3$0$\n  1/3${la1}$/")
})

test('fractional lyrics are kept intact in every part during octave transposition', () => {
  const text = [
    '// @part 1', '1/3$1$ |', '/L: 1/3${la1}$/',
    '// @part 2', '// /L: starts a lyric block', '1/3$2$ |', '  /L: 1/3${la2}$/',
  ].join('\n')
  const expected = text.replace('1/3$1$', "1/3$1'$").replace('1/3$2$', "1/3$2'$")
  assert.equal(transposeOctave(text, 1), expected)
  assert.deepEqual(tokensOf(text), ['1', '2'])
})

test('weighted tuplets keep group length, source spans, and simultaneous attacks', () => {
  const measure = '(2/3$q1. s2$)q$345$ 6 & q$0$ 7 |'
  const spans = findJianpuNoteSpans('4/4\n' + measure)
  assert.deepEqual(spans.map(({ token, index }) => [token, index]), [
    ['q1.', 0], ['s2', 1], ['3', 2], ['4', 3], ['5', 4], ['6', 5], ['7', 1],
  ])
  assert.ok(spans.every(({ token, startColumn, endColumn }) =>
    measure.slice(startColumn, endColumn) === token))
  assert.equal(highlightTypeOf('(2/3$q1. s2$)'), 'tuplet')
  assert.equal(transposeOctave('(2/3$q1. s2$)', 1), "(2/3$q1'. s2'$)")
  assert.deepEqual(tokensOf('$3:2;s1 s2$ |'), [])
  assert.deepEqual(tokensOf('q$123456;6:4$ |'), [])
})

test('playback rate scales tempo and seconds without changing the score tempo map', () => {
  assert.deepEqual(PLAYBACK_RATES, [0.5, 0.8, 1, 1.5, 2])
  for (const rate of PLAYBACK_RATES) {
    const playbackSeconds = toPlaybackSeconds(12, rate)
    assert.equal(toNominalSeconds(playbackSeconds, rate), 12)
  }
  assert.equal(scaledTransportBpm(120, 0.5), 60)
  assert.equal(scaledTransportBpm(80, 0.5), 40)
  assert.equal(toPlaybackSeconds(10, 2), 5)
  assert.equal(toPlaybackSeconds(toNominalSeconds(10, 1), 0.5), 20)
  assert.equal(toPlaybackSeconds(toNominalSeconds(10, 1), 2), 5)
  assert.equal(nominalSecondsToTransportTicks(3, 120, 192), 1152)
  assert.equal(transportTicksToNominalSeconds(1152, 120, 192), 3)
})

test('transport ticks are whole numbers even for floating-point note times', () => {
  // Regression for silent notes from MIDI tempo maps (雨降る窓辺で at 75 BPM,
  // 春来了 at 106 BPM): @tonejs/midi yields times like 0.6000000000000001,
  // which used to produce
  // "144.00000000000003i". Tone's tick regex only accepts /^\d+i$/, so the
  // unmatched string fell back to parseFloat and was treated as 144 seconds,
  // scheduling the note tens of thousands of ticks past the end of the song.
  const cases = [
    [0.6000000000000001, 75, 192, 144],
    [1.2000000000000002, 75, 192, 288],
    [2.8000000000000003, 75, 192, 672],
    [8.49057, 106, 192, 2880],
    [1.9811330000000003, 106, 192, 672],
  ]
  for (const [seconds, bpm, ppq, expected] of cases) {
    const ticks = nominalSecondsToTransportTicks(seconds, bpm, ppq)
    assert.equal(ticks, expected)
    assert.ok(Number.isInteger(ticks), `${ticks} must be an integer`)
    assert.match(String(ticks), /^\d+$/)
  }
})

// The playback highlight matches `span.index === currentNoteIndex`, where the
// index comes from the MIDI the backend generated for the same text. So the span
// count must equal the backend's pitched-event count for every construct, or the
// highlight silently drifts by the difference from that point on.

test('a bare dotted note counts as a note, not a pasted measure label', () => {
  // `5.` is a dotted quarter (docs/jianpu-syntax.md 5.2). A `/^\d+[.:：]$/` guard
  // used to swallow it as a measure number, undercounting every such note.
  assert.deepEqual(tokensOf("1=C\n2/4\n6. q1' |\n2. q4 |"), ['6.', "q1'", '2.', 'q4'])
  for (const degree of [1, 2, 3, 4, 5, 6, 7]) {
    assert.equal(isPlayableToken(`${degree}.`), true, `${degree}. must be a dotted note`)
  }
})

test('pasted measure labels are still skipped', () => {
  // Colon-separated, or dot-separated above the 1-7 degree range.
  assert.deepEqual(tokensOf('1=C\n2/4\n12: 5 5 |'), ['5', '5'])
  assert.deepEqual(tokensOf('1=C\n2/4\n10. 5 |'), ['5'])
  assert.equal(isPlayableToken('272:'), false)
  assert.equal(isPlayableToken('8.'), false)
})

test('dotted and double-dotted rests are still skipped', () => {
  assert.deepEqual(tokensOf('1=C\n2/4\n0. q0 |'), [])
  assert.equal(isPlayableToken('0..'), false)
})

test('empty bars, whole-measure rests and ending closures have no playback attack', () => {
  assert.equal(highlightTypeOf('|'), 'barline')
  assert.equal(highlightTypeOf('w0'), 'rest')
  assert.equal(highlightTypeOf('{~.}'), 'ending')
  assert.deepEqual(tokensOf('3/4\n|: w0 :| {2.} 1 2 3 | {~.}\n|'), ['1', '2', '3'])
})

test('a double-dotted note counts as a note', () => {
  // The backend consumes every trailing dot (jianpu_tokens.py consume_duration_suffix).
  assert.deepEqual(tokensOf("1=C\n4/4\n6.. s1' |"), ['6..', "s1'"])
})

test('the editor colours a token the same way playback and the backend read it', () => {
  // jianpuSyntax and jianpuPlayback keep separate copies of stripEventDecorations.
  // When only one learned to strip every trailing dot, `6..` played and highlighted
  // as a note while the editor greyed it out as unrecognised text.
  assert.equal(highlightTypeOf('6.'), 'note')
  assert.equal(highlightTypeOf('6..'), 'note')
  assert.equal(highlightTypeOf('0.'), 'rest')
  assert.equal(highlightTypeOf('0..'), 'rest')
  assert.equal(highlightTypeOf('10.'), 'metadata')
  assert.equal(highlightTypeOf('12:'), 'metadata')
})

test('inline tempo keeps note highlighting and playback spans', () => {
  const line = 'tempo=80 5 6 7 1 |'
  assert.deepEqual(tokensOf(`1=C\n4/4\n${line}`), ['5', '6', '7', '1'])
  assert.deepEqual(
    tokenizeJianpuLine(line).filter((token) => token.type !== 'plain').map((token) => [
      token.text,
      token.type,
    ]),
    [['tempo=80', 'metadata'], ['5', 'note'], ['6', 'note'], ['7', 'note'], ['1', 'note'], ['|', 'barline']],
  )
})

test('part-aware playback tolerates an incomplete page marker while typing', () => {
  const text = '// @page\n// @part 1 name="A"\n1 2 3 4 |'

  assert.doesNotThrow(() => findJianpuNoteSpans(text))
  assert.deepEqual(tokensOf(text), ['1', '2', '3', '4'])
})

test('octave transpose moves bare dotted notes with everything else', () => {
  // transposeOctave gates on isPlayableToken, so the same guard used to leave
  // dotted notes behind while shifting their neighbours — corrupting the melody.
  // The octave mark sits before the dot; the backend rejects `6.'`.
  assert.equal(transposeOctave("1=C\n2/4\n6. q1' |\n2. q4 |", 1), "1=C\n2/4\n6'. q1'' |\n2'. q4' |")
  assert.equal(transposeOctave("1=C\n2/4\n6'. q1' |", -1), '1=C\n2/4\n6. q1 |')
})

test('span count matches the backend note count on a real score', async () => {
  // Shared with tests/test_jianpu.py::test_playback_alignment_fixture_note_count,
  // which pins the same file to the same number on the backend side. One fixture,
  // two assertions — a copy per stack would drift and stop proving anything.
  const text = await readFile(
    new URL('../../tests/fixtures/playback_alignment.jianpu', import.meta.url),
    'utf8',
  )
  assert.equal(findJianpuNoteSpans(text).length, 180)
})

test('lane separator resets the beat cursor so lane 2 shares onset groups', () => {
  // The backend resets the cursor to the measure start at `&`
  // (parse/jianpu_text.py). Before, `&` was skipped silently and `w1,`
  // landed at beat 4 with a dangling index, drifting the highlight.
  const spans = findJianpuNoteSpans('1=C\n4/4\n0 [1+3] [1+3] [1+3] & w1, |')
  assert.deepEqual(spans.map((span) => [span.token, span.index]), [
    ['[1+3]', 1],
    ['[1+3]', 2],
    ['[1+3]', 3],
    ['w1,', 0],
  ])
})

test('lane separator routes no-part text through timed grouping', () => {
  // Mirrors backend tests/test_repeat_playback.py (`|: w1 & 6 0 0 0 :|`):
  // both notes start at beat 0 and share score_group 0.
  const spans = findJianpuNoteSpans('1=C\n4/4\n|: w1 & 6 0 0 0 :|')
  assert.deepEqual(spans.map((span) => [span.token, span.index]), [
    ['w1', 0],
    ['6', 0],
  ])
})

test('lane separator aligns onset groups across parts', () => {
  // Mirrors backend tests/test_repeat_playback.py UTF-16 case, with both parts
  // repeat-wrapped so each part's first measure lands in the same bucket.
  const text = [
    '// @part 1 name="Piano"',
    '1=C',
    '4/4',
    '|: 1 2 3 4 :|',
    '// @part 2 name="低音"',
    '1=C',
    '4/4',
    '|: 0 [3+#1] [3+#1] [3+#1] & w6, :|',
  ].join('\n')
  const spans = findJianpuNoteSpans(text)
  assert.deepEqual(spans.map((span) => [span.token, span.index]), [
    ['1', 0],
    ['2', 1],
    ['3', 2],
    ['4', 3],
    ['[3+#1]', 1],
    ['[3+#1]', 2],
    ['[3+#1]', 3],
    ['w6,', 0],
  ])
})

test('an unspaced lane separator still splits like the backend tokenizer', () => {
  // The backend tokenizer splits on `&` even without spaces (jianpu_text.py);
  // before, `1&2` was one unplayable token and both notes were dropped.
  const spans = findJianpuNoteSpans('1=C\n4/4\n1&2 |')
  assert.deepEqual(spans.map((span) => [span.token, span.index]), [
    ['1', 0],
    ['2', 0],
  ])
})

test('a lane separator inside the lyric block does not affect spans', () => {
  // maskJianpuLyricBlocks blanks the /L: .../ block before routing, so a
  // lyric `&` must neither trigger timed grouping nor produce spans.
  const spans = findJianpuNoteSpans(
    '1=C\n4/4\n1 2 3 4 |\n5 5 5 5 |\n/L: 一 & 二 | 三 & 四/',
  )
  assert.deepEqual(spans.map((span) => span.token), ['1', '2', '3', '4', '5', '5', '5', '5'])
  assert.deepEqual(spans.map((span) => span.index), [0, 1, 2, 3, 4, 5, 6, 7])
})

test('leading and trailing grace groups do not create playback onsets', () => {
  assert.deepEqual(tokensOf('1=C\n2/4\n^q{2} ^h{3} 4 5 |'), ['4', '5'])
  assert.equal(highlightTypeOf('^q{2}'), 'ornament')
  assert.equal(highlightTypeOf('^h{3}'), 'ornament')
  assert.deepEqual(tokensOf('1=C\n2/4\n$1 ^q{2} ^h{3} 4 5$ 6 |'), ['1', '4', '5', '6'])
})
