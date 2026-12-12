import assert from 'node:assert/strict'
import test from 'node:test'
import { setup, before, edited, transposed, success, settle, deferred, convertViewFunction } from './lib/history-fixture.mjs'
import { nextTick, ref } from 'vue'

test('pasting the first score keeps its written key and allows saving', async (t) => {
  const ctx = setup(t)
  ctx.model.value = edited
  ctx.editor.$.setupState.scheduleKeyChangeCheck('title=Draft\n', edited)
  await nextTick()
  await ctx.editor.flushPendingAutoTranspose('save')
  assert.equal(ctx.model.value, edited)
  assert.deepEqual(ctx.requests, [])
})

test('preview keeps the current text after an ambiguous key edit and saving checks it again', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const preview = ctx.editor.flushPendingAutoTranspose('preview')
  ctx.pending.resolve({ data: { skip_reason: 'unresolvable_key_change' }, error: null })
  await preview

  assert.equal(ctx.model.value, edited)
  assert.equal(ctx.requests.length, 1)
  assert.deepEqual(ctx.warnings, [])
  await assert.rejects(ctx.editor.flushPendingAutoTranspose())
  assert.equal(ctx.requests.length, 2)
  assert.equal(ctx.model.value, edited)
})

test('preview can keep invalid source after the automatic transpose parser skips it', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const preview = ctx.editor.flushPendingAutoTranspose('preview')
  ctx.pending.resolve({ data: { skip_reason: 'parse_error' }, error: null })
  await preview
  assert.equal(ctx.model.value, edited)
  assert.equal(ctx.requests.length, 1)
  assert.deepEqual(ctx.warnings, [])
})

test('Backspace removes the trailing newline after the final Jianpu barline', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertLineBreak', target: { value: `${before}\n`, selectionStart: before.length + 1 } })
  await nextTick()
  assert.equal(model.value, `${before}\n`)

  onInput({ inputType: 'deleteContentBackward', target: { value: before, selectionStart: before.length } })
  await nextTick()
  assert.equal(model.value, before)
})

test('typing a Jianpu barline still inserts a newline and typing a repeat marker removes it', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  model.value = before.slice(0, -1)
  await nextTick()
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertText', data: '|', target: { value: before, selectionStart: before.length } })
  await nextTick()
  assert.equal(model.value, `${before}\n`)

  onInput({ inputType: 'insertText', data: ':', target: { value: `${before}:\n`, selectionStart: before.length + 1 } })
  await nextTick()
  assert.equal(model.value, `${before}:`)
})

test('typing a multi-measure rest attaches the asterisk to its barline', async (t) => {
  const { editor, model } = setup(t, 'convert-history', { enabled: false })
  const rest = '1=C\n4/4\nw0 |'
  model.value = rest.slice(0, -1)
  await nextTick()
  const onInput = editor.$.setupState.onInput
  onInput({ inputType: 'insertText', data: '|', target: { value: rest, selectionStart: rest.length } })
  await nextTick()
  assert.equal(model.value, rest + '\n')

  onInput({ inputType: 'insertText', data: '*', target: { value: rest + '\n*', selectionStart: rest.length + 2 } })
  await nextTick()
  assert.equal(model.value, rest + '*')
  onInput({ inputType: 'insertText', data: '8', target: { value: rest + '*8', selectionStart: rest.length + 2 } })
  await nextTick()
  assert.equal(model.value, rest + '*8')
})

test(`convert: restore saves transposed notes when called during debounce`, async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved.length, 0, 'must not save before the transpose response')
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
  assert.deepEqual(ctx.requests[0], { text: edited, previous_text: before })
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: restore waits for an in-flight transpose without a second request`, async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t, 'convert')
  await ctx.edit()
  t.mock.timers.tick(600)
  assert.equal(ctx.requests.length, 1)
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.saved.length, 0)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

test(`convert: flush runs before the dirty check`, async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  ctx.store.acknowledgeBatchChanges(ctx.store.captureBatchChangeRevision(ctx.originalBatchId), undefined, ctx.originalBatchId)
  assert.equal(ctx.store.hasUnsavedChanges, false)
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  ctx.pending.resolve(success)
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

for (const result of [
  { data: null, error: new Error('offline') },
  { data: { transposed_text: '' }, error: null },
]) {
  test(`convert: failed or skipped transpose cancels restore (${result.error?.message ?? result.data.skip_reason ?? 'empty result'})`, async (t) => {
    const ctx = setup(t, 'convert')
    await ctx.edit()
    const restoring = ctx.restore()
    ctx.pending.resolve(result)
    assert.equal(await restoring, false)
    assert.equal(ctx.saved.length, 0)
    assert.equal(ctx.events.includes('get'), false)
    assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
    assert.equal(ctx.store.currentBatchJianpuText, edited)
    assert.equal(ctx.store.hasUnsavedChanges, true)
    assert.equal(ctx.store.isBusy, false)
    assert.equal(ctx.errors.length, 1)
    assert.equal(await ctx.restore(), false, 'a second restore must not silently save the failed edit')
    assert.equal(ctx.saved.length, 0)
  })
}

test('convert: a syntax error during automatic transposition still permits source persistence', async (t) => {
  const ctx = setup(t, 'convert')
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve({ data: { skip_reason: 'parse_error' }, error: null })
  assert.equal(await restoring, true)
  assert.equal(ctx.requests.length, 1)
  assert.equal(ctx.saved[0].jianpu_text, edited)
  assert.equal(ctx.store.hasUnsavedChanges, false)
})

test(`convert: a save failure keeps the transposed current batch`, async (t) => {
  const ctx = setup(t, 'convert')
  ctx.historyApi.saveBatch = async () => ({ data: null, error: new Error('save failed') })
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve(success)
  assert.equal(await restoring, false)
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
  assert.equal(ctx.store.currentBatchJianpuText, transposed)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: restore without pending edits does not transpose or save`, async (t) => {
  const ctx = setup(t, 'convert')
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.requests.length, 0)
  assert.equal(ctx.saved.length, 0)
  assert.equal(ctx.store.isBusy, false)
})

test(`convert: disabled auto-transpose preserves explicitly edited notes`, async (t) => {
  const ctx = setup(t, 'convert', { enabled: false })
  await ctx.edit()
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.requests.length, 0)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

for (const emptyState of ['no selected batch', 'removed final page']) {
  test(`convert: ${emptyState} edits do not block history replacement`, async (t) => {
    const ctx = setup(t, 'convert', { enabled: false })
    if (emptyState === 'no selected batch') ctx.store.reset()
    else ctx.store.removePage(0)
    await ctx.edit('1 2 3 |')

    assert.equal(ctx.store.currentBatchId, null)
    assert.equal(ctx.store.hasUnsavedChanges, true)
    assert.equal(await ctx.restore(), true)
    assert.equal(ctx.saved.length, 0)
    assert.equal(ctx.errors.length, 0)
  })
}

for (const deletion of ['single deletion', 'delete-all']) {
  test(`convert: ${deletion} of the source batch does not block replacement`, async (t) => {
    const ctx = setup(t, 'convert', { enabled: false })
    ctx.historyApi.saveBatch = async () => ({
      data: null,
      error: Object.assign(new Error('Batch not found'), { status: 404 }),
    })
    await ctx.edit()

    assert.equal(await ctx.restore(), true)
    assert.equal(ctx.store.isBusy, false)
    assert.equal(ctx.errors.length, 0)
  })
}

test('a stale transpose response cannot authorize history replacement', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const restoring = ctx.restore()
  await settle()
  assert.equal(ctx.requests.length, 1)
  ctx.model.value = '1=G\n4/4\n1 2 3 4 |'
  await nextTick()
  ctx.pending.resolve(success)
  assert.equal(await restoring, false)
  assert.equal(ctx.saved.length, 0)
  assert.equal(ctx.store.currentBatchId, ctx.originalBatchId)
})

test('a successful unchanged transpose is safe to save', async (t) => {
  const ctx = setup(t)
  await ctx.edit()
  const restoring = ctx.restore()
  ctx.pending.resolve({ data: { transposed_text: edited }, error: null })
  assert.equal(await restoring, true)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

test('a rejected background request is handled and a restore can retry its original baseline', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t)
  ctx.rekeyApi.rekeyText = async () => { throw new Error('offline') }
  await ctx.edit()
  t.mock.timers.tick(600)
  await settle()
  assert.equal(ctx.editor.transposing, false)
  assert.equal(ctx.store.hasUnsavedChanges, true)
  ctx.rekeyApi.rekeyText = async (request) => {
    ctx.requests.push(request)
    return success
  }
  assert.equal(await ctx.restore(), true)
  assert.deepEqual(ctx.requests, [{ text: edited, previous_text: before }])
  assert.equal(ctx.saved[0].jianpu_text, transposed)
})

test('disabling auto-transpose invalidates an in-flight result without blocking later manual saves', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ctx = setup(t)
  await ctx.edit()
  t.mock.timers.tick(600)
  ctx.settings.jianpuAutoTranspose = false
  await nextTick()
  ctx.pending.resolve(success)
  await settle()
  assert.equal(ctx.model.value, edited)
  assert.equal(await ctx.restore(), true)
  assert.equal(ctx.saved[0].jianpu_text, edited)
})

test('export uses the clicked format once while the pending edit is being committed', async () => {
  const pending = deferred()
  const exportFormat = ref('pdf')
  const saved = []
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const run = convertViewFunction('exportScore', {
    store, exportFormat, isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: () => pending.promise,
    renderExportSvgIds: async () => ['page'],
    finalRenderPageIndex: ref(0),
    getExportFilename: ext => 'score.' + ext,
    exportApi: {
      exportRenderedPdf: async () => ({ file_id: 'pdf' }),
      exportRenderedImages: async () => ({ files: [{ file_id: 'png', filename: 'score.png' }] }),
    },
    requireData: result => result,
    finalizeExport: async ({ fileId }, name) => saved.push([fileId, name]),
    log: { addLog() {} }, message: { success() {} }, t: key => key,
  })
  const first = run()
  const second = run()
  exportFormat.value = 'png'
  pending.resolve(true)
  await Promise.all([first, second])
  assert.deepEqual(saved, [['pdf', 'score.pdf']])
  assert.equal(store.isBusy, false)
})

test('a failed edit flush reports the export error and releases the busy state', async () => {
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const errors = []
  const run = convertViewFunction('exportScore', {
    store, exportFormat: ref('pdf'), isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: async () => { throw new Error('transpose failed') },
    isRenderAborted: () => false, handleJianpuOutputBlocked: () => false, extractErrorLine: () => -1,
    log: { addError: entry => errors.push(entry.key) }, message: { error() {} },
  })
  await run()
  assert.deepEqual(errors, ['convert.message.exportFailed'])
  assert.equal(store.isBusy, false)
})

test('export stops if the active batch changes while committing an edit', async () => {
  const store = { isBusy: false, currentBatchId: 'a', setBusy(value) { this.isBusy = value } }
  const run = convertViewFunction('exportScore', {
    store, exportFormat: ref('pdf'), isRenderingFinal: ref(false), errorLine: ref(-1),
    flushPendingEdits: async () => {
      store.currentBatchId = 'b'
      return true
    },
    renderExportSvgIds: () => assert.fail('must not export a different batch'),
  })
  await run()
  assert.equal(store.isBusy, false)
})
