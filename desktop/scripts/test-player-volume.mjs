import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const here = path.dirname(fileURLToPath(import.meta.url))
const volumePath = path.resolve(here, '../src/renderer/src/utils/playerVolume.ts')
const playerPath = path.resolve(here, '../src/renderer/src/composables/usePlayer.ts')
const componentPath = path.resolve(here, '../src/renderer/src/components/JianpuPlayer.vue')

async function importVolumeModule() {
  const sourceText = fs.readFileSync(volumePath, 'utf8')
  const compiled = ts.transpileModule(sourceText, {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
    fileName: volumePath,
  }).outputText
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)
}

const volume = await importVolumeModule()

test('volume slider adds makeup gain for the quiet bundled samples', () => {
  assert.equal(volume.PLAYER_OUTPUT_CEILING_DB, -1)
  assert.equal(volume.PLAYER_MAX_BOOST_DB, 15)
  assert.equal(volume.playerVolumeRatioToDb(0), -Infinity)
  assert.equal(volume.playerVolumeRatioToDb(-0.1), -Infinity)
  assert.ok(Math.abs(volume.playerVolumeRatioToDb(1) - 15) < 1e-9)
  assert.ok(Math.abs(volume.playerVolumeRatioToDb(1.4) - 15) < 1e-9)
  assert.ok(Math.abs(volume.playerVolumeRatioToDb(0.5) - 8.9794) < 1e-3)
})

test('volume ratio and dB round-trip so the slider never drifts', () => {
  for (const ratio of [0.01, 0.25, 0.5, 0.8, 1]) {
    const db = volume.playerVolumeRatioToDb(ratio)
    assert.ok(Math.abs(volume.playerVolumeDbToRatio(db) - ratio) < 1e-9)
  }
  assert.equal(volume.playerVolumeDbToRatio(-Infinity), 0)
  assert.equal(volume.playerVolumeDbToRatio(Number.NaN), 0)
  assert.equal(volume.playerVolumeDbToRatio(100), 1)
})

test('player routes the sampler through the output limiter', () => {
  const player = fs.readFileSync(playerPath, 'utf8')
  assert.match(player, /new Tone\.Limiter\(PLAYER_OUTPUT_CEILING_DB\)\.toDestination\(\)/)
  assert.match(player, /\.connect\(ensureOutputLimiter\(\)\)/)
  assert.match(player, /outputLimiter\?\.dispose\(\)/)

  const component = fs.readFileSync(componentPath, 'utf8')
  assert.match(component, /playerVolumeDbToRatio\(player\.volume\.value\)/)
})
