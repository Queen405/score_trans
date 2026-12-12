import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

function exportHarness(t, { text = '1 2 3', outputDir = '', fail = false, flushPendingEdits = async () => true } = {}) {
  const calls = []
  const errors = []
  const store = {
    currentBatchId: 'batch', currentBatchLabel: 'score',
    currentBatchPages: [{ musicxmlFileId: 'one' }, { musicxmlFileId: 'two' }],
    setBusy(busy) { this.isBusy = busy },
  }
  const api = {
    saveExportFile: async (body, dir, name) => { calls.push([name, dir, body.buffer.byteLength]); return name },
    openFolder: async dir => calls.push(['open', dir]),
  }
  const previous = { window: globalThis.window, document: globalThis.document }
  globalThis.window = { api }
  globalThis.document = { createElement: () => ({
    click() {
      calls.push(['download', this.download, this.href])
      if (fail) throw new Error('blocked')
    },
  }) }
  t.after(() => Object.assign(globalThis, previous))
  t.mock.method(URL, 'createObjectURL', () => 'blob:score')
  t.mock.method(URL, 'revokeObjectURL', url => calls.push(['release', url]))
  const exportApi = new Proxy({}, { get: (_, name) => async (...args) => {
    calls.push([name, ...args])
    return { data: { file_id: 'out', files: [{ file_id: 'img', filename: 'sheet-2.png' }] } }
  } })
  const load = createLoader({
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/settings': { useSettingsStore: () => ({ outputDir, targetKey: 'G' }) },
    '../stores/log': { useLogStore: () => ({ addLog() {}, addError(entry) { errors.push(entry.key) } }) },
    'naive-ui': { useMessage: () => ({ success() {}, error() { calls.push(['error']) } }) },
    '../i18n': { t: key => key, present: String },
    '../api/client': {
      requireData: async promise => (await promise).data,
      fetchFileBlob: id => ({ data: new Blob([id]) }),
    },
    '../api/export': { exportApi },
  })
  const controller = load('composables/useScoreExport.ts').useScoreExport({
    isRenderingFinal: { value: false }, errorLine: {}, jianpuText: { value: text },
    finalRenderPageIndex: { value: 1 }, renderExportSvgIds: async () => ['a', 'b'],
    flushPendingEdits, handleJianpuOutputBlocked: () => false, extractErrorLine: () => -1,
  })
  async function run(format) {
    controller.exportFormat.value = format
    await controller.exportScore()
    assert.equal(store.isBusy, false)
    return calls
  }
  return { run, store, controller, calls, errors }
}

test('PNG downloads the active page and releases its URL even if the click fails', async t => {
  const { run } = exportHarness(t, { fail: true })
  assert.deepEqual(await run('png'), [
    ['exportRenderedImages', ['b'], 'score.png', 300, 'png'],
    ['download', 'sheet-2.png', 'blob:score'], ['release', 'blob:score'], ['error'],
  ])
})

test('PDF saves all pages to the configured folder', async t => {
  const { run } = exportHarness(t, { outputDir: ' output ' })
  assert.deepEqual(await run('pdf'), [
    ['exportRenderedPdf', ['a', 'b'], 'score.pdf'], ['score.pdf', 'output', 3], ['open', 'output'],
  ])
})

for (const [format, method] of [['mid', 'exportMidi'], ['musicxml', 'exportMusicXml']]) {
  test(format + ' uses editor text before source files', async t => {
    const { run } = exportHarness(t)
    const [call] = await run(format)
    assert.equal(call[0], method + 'Text')
    assert.equal(call[1].jianpu_text, '1 2 3')
  })
  test(format + ' preserves ordered sources when editor text is empty', async t => {
    const { run } = exportHarness(t, { text: '' })
    const [call] = await run(format)
    assert.equal(call[0], method)
    assert.deepEqual(call[1].musicxml_file_ids, ['one', 'two'])
  })
}

test('export uses the clicked format once while the pending edit is being committed', async t => {
  let release
  const pending = new Promise(resolve => { release = resolve })
  const { controller, store, calls } = exportHarness(t, { flushPendingEdits: () => pending })
  const first = controller.exportScore()
  const second = controller.exportScore()
  assert.equal(store.isBusy, true)
  controller.exportFormat.value = 'png'
  release(true)
  await Promise.all([first, second])
  assert.deepEqual(calls, [
    ['exportRenderedPdf', ['a', 'b'], 'score.pdf'],
    ['download', 'score.pdf', 'blob:score'], ['release', 'blob:score'],
  ])
  assert.equal(store.isBusy, false)
})

test('a failed edit flush reports the export error and releases the busy state', async t => {
  const { run, errors } = exportHarness(t, {
    flushPendingEdits: async () => { throw new Error('transpose failed') },
  })
  assert.deepEqual(await run('pdf'), [['error']])
  assert.deepEqual(errors, ['convert.message.exportFailed'])
})

test('export stops if the active batch changes while committing an edit', async t => {
  const { run, store } = exportHarness(t, {
    flushPendingEdits: async () => {
      store.currentBatchId = 'another-batch'
      return true
    },
  })
  assert.deepEqual(await run('pdf'), [])
})
