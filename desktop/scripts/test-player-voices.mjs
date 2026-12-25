import assert from 'node:assert/strict'
import test from 'node:test'
import * as vue from 'vue'
import { createLoader } from './lib/load-source.mjs'


test('MIDI timeline keeps track and channel identity for overlapping notes', () => {
  const load = createLoader()
  const midi = {
    duration: 2,
    tracks: [
      { channel: 0, notes: [{ ticks: 0, time: 0, duration: 2, name: 'C4', velocity: 0.8 }] },
      { channel: 1, notes: [{ ticks: 0, time: 0, duration: 0.5, name: 'C4', velocity: 0.7 }] },
    ],
    header: {
      meta: [],
      ppq: 480,
      tempos: [],
      ticksToSeconds: tick => tick / 480,
      secondsToTicks: seconds => seconds * 480,
    },
  }

  const timeline = load('utils/midiTimeline.ts').createMidiTimeline(midi)

  assert.deepEqual(
    timeline.notes.map(note => [note.trackIndex, note.channel, note.duration]),
    [[0, 0, 2], [1, 1, 0.5]],
  )
})


test('sampler voices release independently and share volume and disposal', async t => {
  const instances = []
  class Sampler {
    constructor(options) {
      this.onload = options.onload
      this.volume = { value: 0 }
      this.releaseCalls = 0
      this.disposed = false
      instances.push(this)
      queueMicrotask(() => this.onload?.())
    }
    connect() { return this }
    releaseAll() { this.releaseCalls += 1 }
    dispose() { this.disposed = true }
  }
  const load = createLoader({
    tone: { Sampler, getContext: () => ({}) },
    '../audio/playerOutputLimiter': {
      createPlayerOutputLimiter: async () => ({ port: { postMessage() {} } }),
      disposePlayerOutputLimiter() {},
    },
    './playerOutputLimiter': {
      createPlayerOutputLimiter: async () => ({ port: { postMessage() {} } }),
      disposePlayerOutputLimiter() {},
    },
  })
  const scope = vue.effectScope()
  t.after(() => scope.stop())
  const pool = scope.run(() => load('composables/usePlayerPiano.ts').usePlayerPiano(() => false))

  await pool.ensurePiano()
  await pool.ensurePianoVoices(['0:0', '1:1'])

  const first = pool.pianoFor('0:0')
  const second = pool.pianoFor('1:1')
  assert.equal(first, pool.piano.value)
  assert.notEqual(second, first)
  pool.release()
  assert.equal(first.releaseCalls, 1)
  assert.equal(second.releaseCalls, 1)
  pool.setVolumeDb(-3)
  assert.equal(first.volume.value, -3)
  assert.equal(second.volume.value, -3)
  pool.disposePiano()
  assert.ok(instances.every(instance => instance.disposed))
})


test('pause and seek release currently sounding sources', t => {
  const transport = {
    bpm: { value: 120 },
    PPQ: 480,
    ticks: 0,
    state: 'paused',
    pause() { this.state = 'paused' },
  }
  let releases = 0
  const load = createLoader({
    vue: { ...vue, onUnmounted() {} },
    tone: { getTransport: () => transport },
    '../api/client': { authenticatedFetch: async () => new Response() },
    './usePlayerPiano': {
      usePlayerPiano: () => ({
        piano: vue.shallowRef(null),
        ensurePiano: async () => null,
        ensurePianoVoices: async () => {},
        pianoFor: () => null,
        release: () => { releases += 1 },
        disposePiano() {},
        volume: vue.ref(0),
        setVolumeDb() {},
        setVolumeRatio() {},
      }),
    },
  })
  const scope = vue.effectScope()
  t.after(() => scope.stop())
  const player = scope.run(() => load('composables/usePlayer.ts').usePlayer())

  player.pause()
  player.seekTo(0)

  assert.equal(releases, 2)
})
