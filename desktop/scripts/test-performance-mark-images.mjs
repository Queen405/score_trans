import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import ts from 'typescript'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const sourcePath = path.resolve(here, '../src/renderer/src/utils/performanceMarkImages.ts')
let source = fs.readFileSync(sourcePath, 'utf8')
source = source.replace(
  /const images = import\.meta\.glob\([\s\S]*?\) as Record<string, string>/,
  'const images = new Proxy({}, { get: (_, key) => key }) as Record<string, string>',
)
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  fileName: sourcePath,
}).outputText
const { performanceMarkImage } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
)
const assetDir = path.resolve(here, '../src/renderer/src/assets/marks')

const profileCases = {
  general: ['accent', 'marcato', 'tenuto', 'staccato', 'staccatissimo', 'turn', 'inverted-turn', 'trill-mark', 'fermata', 'slur'],
  erhu: [
    'accent', 'marcato', 'tenuto', 'staccato', 'staccatissimo', 'turn', 'inverted-turn', 'trill-mark', 'fermata',
    'tremolo', 'continuous-slide', 'down-bow', 'up-bow', 'throw-bow',
    'fingering-1', 'fingering-2', 'fingering-3', 'fingering-4',
    'natural-harmonic', 'artificial-harmonic', 'pluck', 'scoop', 'plop',
    'finger-pad-slide', 'doit', 'falloff', 'lower-return-slide', 'upper-return-slide',
    'upper-trill', 'lower-trill', 'open-string', 'inner-string', 'outer-string',
    'breath-mark', 'hook-string', 'tremolo-measure',
  ],
  ruan: [
    'accent', 'marcato', 'tenuto', 'staccato', 'staccatissimo', 'turn', 'inverted-turn', 'trill-mark', 'fermata',
    'tremolo', 'continuous-slide', 'natural-harmonic', 'string-sweep', 'arpeggio',
    'reverse-arpeggio', 'tremolo-measure',
  ],
  guzheng: [
    'accent', 'marcato', 'tenuto', 'staccato', 'staccatissimo', 'turn', 'inverted-turn', 'trill-mark', 'fermata',
    'tremolo', 'continuous-slide', 'natural-harmonic', 'scoop', 'plop',
    'guzheng-sweep-tremolo', 'string-sweep', 'guzheng-double-tuo', 'guzheng-double-mo',
    'arpeggio', 'reverse-arpeggio', 'guzheng-board-front-flower', 'guzheng-on-beat-flower',
    'guzheng-ascending-scrape', 'guzheng-descending-scrape', 'guzheng-vibrato',
    'guzheng-ornament-up-slide', 'guzheng-ornament-down-slide', 'tremolo-measure',
  ],
}

const expectedInstrumentFiles = {
  ruan: {
    tremolo: '36-ruan-tremolo.png',
    'continuous-slide': '37-ruan-continuous-slide.png',
    'natural-harmonic': '38-ruan-natural-harmonic.png',
    'string-sweep': '39-ruan-string-sweep.png',
    arpeggio: '40-ruan-arpeggio.png',
    'tremolo-measure': '41-ruan-tremolo-measure.png',
  },
  guzheng: {
    tremolo: '42-guzheng-tremolo.png',
    'continuous-slide': '43-guzheng-continuous-slide.png',
    'continuous-slide-down': '44-guzheng-continuous-slide-down.png',
    'natural-harmonic': '45-guzheng-natural-harmonic.png',
    scoop: '46-guzheng-scoop.png',
    plop: '47-guzheng-plop.png',
    'guzheng-sweep-tremolo': '48-guzheng-guzheng-sweep-tremolo.png',
    'string-sweep': '49-guzheng-string-sweep.png',
    'guzheng-double-tuo': '50-guzheng-guzheng-double-tuo.png',
    'guzheng-double-mo': '51-guzheng-guzheng-double-mo.png',
    arpeggio: '52-guzheng-arpeggio.png',
    'guzheng-board-front-flower': '53-guzheng-guzheng-board-front-flower.png',
    'guzheng-on-beat-flower': '54-guzheng-guzheng-on-beat-flower.png',
    'guzheng-ascending-scrape': '55-guzheng-guzheng-ascending-scrape.png',
    'guzheng-descending-scrape': '56-guzheng-guzheng-descending-scrape.png',
    'guzheng-vibrato': '57-guzheng-guzheng-vibrato.png',
    'guzheng-ornament-up-slide': '58-guzheng-guzheng-ornament-up-slide.png',
    'guzheng-ornament-down-slide': '59-guzheng-guzheng-ornament-down-slide.png',
    'tremolo-measure': '60-guzheng-tremolo-measure.png',
  },
}

for (const [profile, ids] of Object.entries(profileCases)) {
  test(`${profile}: every API mark has a real preview image`, () => {
    for (const id of ids) {
      const url = performanceMarkImage(profile, id)
      assert.ok(url, `${profile}/${id} has no mapping`)
      const file = path.join(assetDir, path.basename(url))
      assert.equal(fs.existsSync(file), true, `${profile}/${id} missing ${file}`)
    }
  })
}

test('instrument images stay aligned with their cropped case numbers', () => {
  for (const [profile, images] of Object.entries(expectedInstrumentFiles)) {
    for (const [id, filename] of Object.entries(images)) {
      assert.equal(
        path.basename(performanceMarkImage(profile, id)),
        filename,
        `${profile}/${id} points to the wrong cropped image`,
      )
    }
  }
})

test('profile-specific marks never reuse another instrument image', () => {
  assert.notEqual(
    performanceMarkImage('erhu', 'tremolo'),
    performanceMarkImage('ruan', 'tremolo'),
  )
  assert.notEqual(
    performanceMarkImage('ruan', 'continuous-slide'),
    performanceMarkImage('guzheng', 'continuous-slide'),
  )
  assert.equal(performanceMarkImage('general', 'unknown'), undefined)
})
