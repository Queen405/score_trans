import assert from 'node:assert/strict'
import test from 'node:test'
import * as vue from 'vue'
import { createLoader } from './lib/load-source.mjs'

function fixture(t) {
  const requests = []
  const actions = []
  let mount
  const send = body => new Promise(resolve => requests.push({
    body,
    finish: id => resolve({ file_id: id }),
  }))
  const load = createLoader({
    vue: { ...vue, onMounted(fn) { mount = fn } },
    '../api/client': { getFileURL: id => id, requireData: request => request, ApiError: Error },
    '../api/export': { exportApi: { exportMidiText: send, exportMidi: send } },
    '../i18n': { t: key => key, present: String },
    '../stores/log': { useLogStore: () => ({ addError: () => actions.push('error') }) },
    '../stores/settings': { useSettingsStore: () => ({ targetKey: 'G' }) },
    '../utils/midiSourceMap': { playbackTextHash: text => 'hash-' + text },
    'naive-ui': { useMessage: () => ({ error: () => actions.push('toast') }) },
  })
  const player = {
    isReady: vue.ref(false), isPlaying: vue.ref(false), error: vue.ref(''),
    play() { actions.push('play') },
    loadMidi(url, hash) { actions.push([url, hash]); this.isReady.value = true },
    setRate(rate) { actions.push(['rate', rate]) },
    unload() { this.isReady.value = false; actions.push('unload') },
  }
  const scope = vue.effectScope()
  t.after(() => scope.stop())
  const props = vue.reactive({ jianpuText: '1', musicxmlFileIds: ['xml'], sessionKey: 'a' })
  const preview = scope.run(() => load('composables/useMidiPreview.ts').useMidiPreview(props, player))
  mount()
  return { requests, props, actions, preview, scope }
}

test('a click during preload shares one MIDI request and uses the source hash', async t => {
  const { requests, actions, preview } = fixture(t)
  const played = preview.togglePlay()
  assert.equal(requests.length, 1)
  assert.equal(requests[0].body.playback_preview, true)
  requests[0].finish('midi')
  await played
  assert.deepEqual(actions, [['midi', 'hash-1'], 'play'])
})

test('a late result cannot clear a newer wait, even after switching back to the same text', async t => {
  const { requests, props, actions, preview } = fixture(t)
  const old = preview.togglePlay()
  props.jianpuText = '2'
  await vue.nextTick()
  props.jianpuText = '1'
  await vue.nextTick()
  assert.equal(requests.length, 1)
  const latest = preview.togglePlay()
  requests[0].finish('old')
  await old
  assert.equal(preview.isGenerating.value, true)
  requests[1].finish('fresh')
  await latest
  assert.deepEqual(actions, ['unload', 'unload', ['fresh', 'hash-1'], 'play'])
})

test('a new session resets rate and disposing prevents pending MusicXML playback', async t => {
  const { requests, props, actions, preview, scope } = fixture(t)
  props.sessionKey = 'b'
  props.jianpuText = ''
  await vue.nextTick()
  const latest = preview.togglePlay()
  assert.deepEqual(requests[1].body.musicxml_file_ids, ['xml'])
  assert.equal(requests[1].body.target_key, 'G')
  scope.stop()
  requests[0].finish('previous')
  requests[1].finish('disposed')
  await latest
  assert.deepEqual(actions, ['unload', ['rate', 1]])
})
