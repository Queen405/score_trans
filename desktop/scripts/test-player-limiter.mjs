import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const ceilingDb = -1.5

const workletPath = new URL('../src/renderer/src/audio/playerLimiter.worklet.js', import.meta.url)
const worklet = fs.readFileSync(workletPath, 'utf8')

function createLimiter(sampleRate) {
  let Processor
  vm.runInNewContext(worklet, {
    sampleRate,
    AudioWorkletProcessor: class { port = {} },
    registerProcessor: (_name, type) => { Processor = type },
  })
  return new Processor({ processorOptions: { ceilingDb } })
}

function runLimiter(left, right, sampleRate) {
  const processor = createLimiter(sampleRate)
  const output = [new Float32Array(left.length), new Float32Array(left.length)]
  for (let start = 0; start < left.length; start += 128) {
    const end = start + 128
    processor.process([[left.subarray(start, end), right.subarray(start, end)]], [output.map((c) => c.subarray(start, end))])
  }
  return { output, delay: processor.delay }
}

test('look-ahead limiter passes quiet single notes at unity', () => {
  const quiet = Float32Array.from({ length: 4096 }, (_, index) => Math.sin(index / 10) * 0.4)
  const { output, delay } = runLimiter(quiet, quiet, 48000)
  assert.deepEqual(output[0].subarray(delay), quiet.subarray(0, quiet.length - delay))
})

test('look-ahead limiter caps peaks at block boundaries and links stereo gains', () => {
  for (const sampleRate of [44100, 48000]) {
    const lookAhead = Math.round(sampleRate * 0.01)
    const left = new Float32Array(2048).fill(0.2)
    for (const position of [0, lookAhead - 1, lookAhead, 127, 128, 511, 512]) left[position] = 2.5
    const right = left.map((sample) => -sample / 2)
    const { output, delay } = runLimiter(left, right, sampleRate)
    const peak = Math.max(...output[0].map(Math.abs))
    assert.ok(Math.abs(peak - 10 ** (ceilingDb / 20)) < 1e-6)
    assert.ok(output[0][delay + lookAhead - 2] < left[lookAhead - 2], 'ramps down ahead of the next peak')
    for (let frame = delay; frame < left.length; frame++) {
      assert.ok(Math.abs(output[0][frame] + 2 * output[1][frame]) < 1e-6)
    }
  }
})

test('resetting makeup mid-note ramps the gain back to unity', () => {
  const processor = createLimiter(48000)
  const input = new Float32Array(128).fill(0.125)
  const output = [new Float32Array(128), new Float32Array(128)]
  const render = () => processor.process([[input, input]], [output])
  for (let block = 0; block < 5; block++) render()

  // Start at the gain reached after a previously limited passage.
  processor.makeupDb = 6
  processor.gainDb = 6
  render()
  const previousSample = output[0].at(-1)
  processor.port.onmessage({ data: 'reset-makeup' })
  render()

  assert.ok(Math.abs(output[0][0] - previousSample) < 0.002)
  assert.ok(output[0].at(-1) < output[0][0])
  for (let block = 0; block < 4; block++) render()
  assert.ok(Math.abs(output[0].at(-1) - input[0]) < 1e-6)
})
