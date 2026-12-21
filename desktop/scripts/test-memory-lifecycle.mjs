import assert from 'node:assert/strict'
import test from 'node:test'
import { createRequire } from 'node:module'
import { createLoader } from './lib/load-source.mjs'

const { ref, reactive, effectScope, nextTick } = createRequire(import.meta.url)('vue')

test('windowed highlights retain global UTF-16 coordinates, lyric blocks, diagnostics and source hover', () => {
  const { useEditorHighlight } = createLoader()('composables/editor/useEditorHighlight.ts')
  const prefix = 'title=🎵\n/L: 一\n' + '歌词\n'.repeat(100) + '尾/\n'
  const offset = prefix.length
  const props = reactive({
    modelValue: prefix + '1 2 3 4 |',
    syntaxHighlight: true,
    syntaxDiagnostics: [{ id: 'warn', severity: 'warning', start: offset + 2, end: offset + 3 }],
    activeDiagnosticId: 'warn',
  })
  const viewport = {
    scrollTop: ref(0), scrollLeft: ref(8), viewportHeight: ref(160), editorMetrics: ref({ lineHeight: 22.75 }),
  }
  const anchor = ref({ start_utf16: offset + 4, end_utf16: offset + 5 })
  const { highlightedLines, highlightScrollStyle } = useEditorHighlight(props, anchor, viewport)
  assert.ok(highlightedLines.value.length < 60)
  viewport.scrollTop.value = 96 * 22.75
  assert.equal(highlightedLines.value[0][0].type, 'lyrics')
  assert.equal(highlightScrollStyle.value.transform, 'translate(-8px, -273px)')
  const tokens = highlightedLines.value.at(-1)
  assert.equal(tokens.find(t => t.activeDiagnostic && t.syntaxWarning).text, '2')
  assert.equal(tokens.find(t => t.sourceNoteLinkHover).text, '3')
  viewport.viewportHeight.value = 0
  assert.deepEqual(highlightedLines.value, [])
  props.modelValue = '1 |'
  viewport.scrollTop.value = 0
  viewport.viewportHeight.value = 160
  assert.equal(highlightedLines.value[0].map(t => t.text).join(''), '1 |')
})

test('the piano releases only after a continuous unloaded interval and reloads at the same volume', async t => {
  const timers = new Set()
  const previous = globalThis.window
  globalThis.window = {
    setTimeout(fn, delay) { assert.equal(delay, 120_000); timers.add(fn); return fn },
    clearTimeout(fn) { timers.delete(fn) },
  }
  const scope = effectScope()
  t.after(() => { scope.stop(); globalThis.window = previous })
  let disposed = 0
  let disconnected = 0
  class Sampler {
    constructor(options) { this.volume = { value: options.volume }; queueMicrotask(options.onload) }
    connect() { return this }
    dispose() { disposed++ }
  }
  const { usePlayerPiano } = createLoader({
    tone: { Sampler, getContext: () => ({}) },
    '../audio/playerOutputLimiter': {
      createPlayerOutputLimiter: async () => ({ port: { postMessage() {} } }),
      disposePlayerOutputLimiter: () => { disconnected++ },
    },
  })('composables/usePlayerPiano.ts')
  const unloaded = ref(false)
  const audio = scope.run(() => usePlayerPiano(() => unloaded.value))
  const original = await audio.ensurePiano()
  audio.setVolumeDb(-9)
  assert.equal(timers.size, 0)
  unloaded.value = true
  await nextTick()
  assert.equal(timers.size, 1)
  unloaded.value = false
  await nextTick()
  assert.equal(timers.size, 0)
  assert.equal(await audio.ensurePiano(), original)
  unloaded.value = true
  await nextTick()
  for (const fire of timers) fire()
  assert.equal(disposed, 1)
  assert.equal(disconnected, 1)
  assert.equal(audio.piano.value, null)
  unloaded.value = false
  const next = await audio.ensurePiano()
  assert.notEqual(next, original)
  assert.equal(next.volume.value, -9)
  audio.disposePiano()
})
