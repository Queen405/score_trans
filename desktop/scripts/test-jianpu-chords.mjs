import { createLoader } from './lib/load-source.mjs'
import assert from 'node:assert/strict'
import test from 'node:test'

const load = createLoader()
const syntax = load('utils/jianpuSyntax.ts')
const playback = load('utils/jianpuPlayback.ts')
const transpose = load('utils/jianpuTranspose.ts')
const measureIndex = load('utils/jianpuMeasureIndex.ts')

const sample = [
  '1=C',
  '4/4',
  '1 2 3 4 | 5 6 7 1\' |',
  '/L: 春 风 吹 来 | 花 开 草 长 /',
  '/C: {C/G} q{Am7} 1/3${G7}$ 1/3$0$ {D} | {F} /',
].join('\n')

test('chord block range ignores slash chords and fraction advance', () => {
  const { start, end } = syntax.findChordBlockRange(sample)
  assert.ok(start >= 0 && end > start)
  const body = sample.slice(start, end)
  assert.match(body, /\{C\/G\}/)
  assert.match(body, /\{D\} \| \{F\}/)
  const lines = syntax.chordBlockLineIndexes(sample)
  const lastLine = sample.split('\n').length - 1
  assert.equal(lines.has(lastLine), true)
  assert.equal(lines.has(2), false)

  const masked = syntax.maskJianpuChordBlocks(sample)
  assert.equal(masked.length, sample.length)
  assert.ok(!masked.includes('C/G'))
  assert.ok(masked.includes('/L:'))
})

test('unclosed chord brace does not swallow later bar separators or block end', () => {
  const text = '1=C\n4/4\n1 2 3 4 | 5 6 7 1\' | 1 2 3 4 |\n/C: {C} | q{Am7 | {G7} /'
  const { start, end } = syntax.findChordBlockRange(text)
  assert.ok(end > start)
  const lines = syntax.chordBlockLineIndexes(text)
  assert.equal(lines.has(3), true)
  assert.equal(lines.has(2), false)
})

test('chord block lines get chord token highlight and do not affect note spans or keys', () => {
  const tokens = syntax.tokenizeJianpuLine('/C: {C/G} h{Am7} /')
  assert.deepEqual(tokens.map(t => t.type), ['chords'])

  const notes = playback.findJianpuNoteSpans(sample)
  assert.equal(notes.length, 8)
  // & 仅在 /C: 内也不应触发复调切分
  const withLane = '1 2 | 3 4 |\n/C: {C} & {G} /'
  assert.equal(playback.findJianpuNoteSpans(withLane).length, 4)

  const withFakeKey = '1=C\n1 2 3 4 |\n/C: {C1=} {G7} /'
  assert.deepEqual(transpose.detectKeyChanges(withFakeKey).map(k => k.key), ['C'])

  const transposedOctave = transpose.transposeOctave(sample, 1)
  const chordLineBefore = sample.split('\n').at(-1)
  const chordLineAfter = transposedOctave.split('\n').at(-1)
  assert.equal(chordLineAfter, chordLineBefore)
})

test('measure counting and page sections ignore chord block bars and lanes', () => {
  const idx = measureIndex.jianpuMeasureIndex(sample)
  assert.equal(idx.pages[0].measureCount, 2)
  assert.equal(idx.pages[0].lastMeasureNumber, 2)

  const multi = [
    '// @part 1 name="A"',
    '1 2 3 4 | 5 6 7 8 |',
    '/C: {C} | {G} /',
    '// @part 2 name="B"',
    '1 2 3 4 |',
    '/C: {C} | {G} /',
  ].join('\n')
  const multiIdx = measureIndex.jianpuMeasureIndex(multi)
  assert.equal(multiIdx.pages[0].measureCount, 2)
  const labels = multiIdx.labels
  assert.ok(labels[2] === '' || typeof labels[2] === 'string')
})

test('transposeChordLabels moves root and bass by semitones without changing timing or bars', () => {
  const text = '/C: q0 {C/G} q{Am7} & {0} h{C} 3/4${G7}$ 2/3$0$ Dm7 | C /'
  assert.equal(
    transpose.transposeChordLabels(text, 2, 'D'),
    '/C: q0 {D/A} q{Bm7} & {0} h{D} 3/4${A7}$ 2/3$0$ Em7 | D /',
  )
  assert.equal(
    transpose.transposeChordLabels('/C: {C} {Am7} {C/G} /', 7, 'G'),
    '/C: {G} {Em7} {G/D} /',
  )
  assert.equal(
    transpose.transposeChordLabels('/C: {G} {Em7} {D/A} /', -7, 'C'),
    '/C: {C} {Am7} {G/D} /',
  )
  assert.equal(transpose.transposeChordLabels('/C: {A} /', 1, 'F'), '/C: {Bb} /')
  assert.equal(transpose.transposeChordLabels(text, 0, 'C'), text)
  // Multi-part documents: each /C: block is moved, /L: is untouched.
  const multi = '1=C\n1 2 |\n/C: {C} {Am7} /\n// @part 2\n1=C\n3 4 |\n/L: C G /\n/C: {F/C} /'
  assert.equal(
    transpose.transposeChordLabels(multi, 7, 'G'),
    '1=C\n1 2 |\n/C: {G} {Em7} /\n// @part 2\n1=C\n3 4 |\n/L: C G /\n/C: {C/G} /',
  )
})

test('transposeChordLabels keeps spaces, ampersands and bars inside braced labels intact', () => {
  const line = '/C: {C7(#5 & #9)} | h{C/G} | q{C<>&"} | w{Gadd 9} /'
  const moved = transpose.transposeChordLabels(line, 2, 'D')
  assert.equal(moved, '/C: {D7(#5 & #9)} | h{D/A} | q{D<>&"} | w{Aadd 9} /')
  assert.equal(
    transpose.transposeChordLabels(line, -2, 'Bb'),
    '/C: {Bb7(#5 & #9)} | h{Bb/F} | q{Bb<>&"} | w{Fadd 9} /',
  )
  assert.equal(
    transpose.transposeChordLabels('/C: 3/4${F7(#5 & b13)}$ {A|B} /', 5, 'C'),
    '/C: 3/4${A#7(#5 & b13)}$ {D|B} /',
  )
})
