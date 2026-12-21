import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const here = path.dirname(fileURLToPath(import.meta.url))
const manifestPath = path.resolve(here, '../src/renderer/src/utils/pianoSamples.ts')
const compiled = ts.transpileModule(fs.readFileSync(manifestPath, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText
const { PIANO_BASE_URL, PIANO_SAMPLER_URLS } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
)

const expectedNames = []
for (let midi = 21; midi <= 108; midi += 3) {
  const pitch = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'][midi % 12]
  expectedNames.push(`${pitch}${Math.floor(midi / 12) - 1}`)
}

test('local piano manifest covers the complete 88-key range with 30 samples', () => {
  assert.equal(PIANO_BASE_URL, './audio/piano/')
  assert.deepEqual(Object.keys(PIANO_SAMPLER_URLS), expectedNames)
  const directory = path.resolve(here, '../src/renderer/public/audio/piano')
  for (const name of expectedNames) {
    const filename = PIANO_SAMPLER_URLS[name]
    const data = fs.readFileSync(path.join(directory, filename))
    assert.equal(filename, `${name.replace('#', 's')}v1.mp3`)
    assert.ok(data.length > 1000, filename)
    assert.ok(data.subarray(0, 3).toString() === 'ID3' || data[0] === 0xff, filename)
  }
  assert.equal(fs.readdirSync(directory).filter((name) => name.endsWith('.mp3')).length, 30)
  const notice = fs.readFileSync(path.join(directory, 'NOTICE.txt'), 'utf8')
  assert.match(notice, /Alexander Holm/)
  assert.match(notice, /CC BY 3\.0/)
})
