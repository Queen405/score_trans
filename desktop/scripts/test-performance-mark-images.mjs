import assert from 'node:assert/strict'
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
