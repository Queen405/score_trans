import { componentSources } from './lib/component-sources.mjs'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

const source = componentSources(new URL('../src/renderer/src/components/PublicationPreview.vue', import.meta.url)).source
import { createLoader } from './lib/load-source.mjs'
import { effectScope, ref } from 'vue'
const measureUtils = readFileSync(new URL('../src/renderer/src/utils/measureEdits.ts', import.meta.url), 'utf8')

function loadCommit() {
  const start = source.indexOf('function commitMeasureEdit()')
  const end = source.indexOf('function handleMeasureOutsideClick', start)
  const compiled = ts.transpileModule(source.slice(start, end), {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText
  const box = { part_index: 0, index: 1, source_start: 10, source_end: 20 }
  const measureEditor = { value: { box, original: '1', pendingDraft: null } }
  const measureDraft = { value: '2' }
  const events = []
  let restored = 0
  const props = { measureBoxes: [{ ...box, source_end: 25 }] }
  const actions = new Function(
    'measureEditor', 'measureDraft', 'props', 'captureMeasureEditorState', 'restoreMeasureEditorState', 'emit', 'cancelMeasureEdit',
    `let pendingCommit = null; const measureKey = (box) => box.index; ${compiled}; return { commit: commitMeasureEdit, confirm: confirmMeasureEdit }`,
  )(measureEditor, measureDraft, props, () => {}, () => { restored++ }, (_, payload) => events.push(payload), () => { measureEditor.value = null })
  return { measureEditor, measureDraft, events, ...actions, restored: () => restored }
}

test('two component actions share a pending local commit and adopt updated offsets', async () => {
  const { measureEditor, events, commit } = loadCommit()
  const first = commit()
  assert.equal(commit(), first)
  assert.equal(events.length, 1)
  events[0].onSettled(true)
  assert.equal(await first, true)
  assert.equal(measureEditor.value.original, '2')
  assert.equal(measureEditor.value.box.source_end, 25)
  assert.equal(await commit(), true)
  assert.equal(events.length, 1)
})

test('a rejected edit keeps the source input and the original baseline', async () => {
  const { measureEditor, measureDraft, events, commit, restored } = loadCommit()
  const pending = commit()
  events[0].onSettled(false)
  assert.equal(await pending, false)
  assert.equal(measureDraft.value, '2')
  assert.equal(measureEditor.value.original, '1')
  assert.equal(restored(), 1)
})

test('explicit confirmation closes the editor only after the draft is accepted', async () => {
  const { measureEditor, measureDraft, events, confirm } = loadCommit()
  const rejected = confirm()
  events[0].onSettled(false)
  await rejected
  assert.equal(measureDraft.value, '2')
  assert.equal(measureEditor.value.original, '1')

  const accepted = confirm()
  assert.ok(measureEditor.value)
  events[1].onSettled(true)
  await accepted
  assert.equal(measureEditor.value, null)
})

test('explicit confirmation closes an unchanged measure without emitting a commit', async () => {
  const { measureEditor, measureDraft, events, confirm } = loadCommit()
  measureDraft.value = measureEditor.value.original
  await confirm()
  assert.equal(measureEditor.value, null)
  assert.equal(events.length, 0)
})

test('local note digit changes preserve the playback timeline without accepting rhythm changes', () => {
  const start = measureUtils.indexOf('export function isPitchOnlyMeasureEdit')
  const end = measureUtils.indexOf('export function rebaseMeasureBox', start)
  const compiled = ts.transpileModule(measureUtils.slice(start, end).replace('export function', 'function'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText
  const canTrack = new Function(`${compiled}; return isPitchOnlyMeasureEdit`)()
  assert.equal(canTrack('q1 q2 3 4 |', 'q2 q3 1 4 |'), true)
  assert.equal(canTrack('q1 q2 3 4 |', '1 q2 3 4 |'), false)
  assert.equal(canTrack('1 2 3 4 |', '0 2 3 4 |'), false)
  assert.equal(canTrack('4/4\n1 2 3 4 |', '3/4\n1 2 3 4 |'), false)
})

test('a structural edit rebases later offsets on the same source page only', () => {
  const start = measureUtils.indexOf('export function measureBoxKey')
  const end = measureUtils.indexOf('function storageKey', start)
  const compiled = ts.transpileModule(measureUtils.slice(start, end).replaceAll('export function ', 'function '), {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText
  const rebase = new Function(`${compiled}; return rebaseMeasureBox`)()
  const box = { part_index: 0, index: 1, source_start: 10, source_end: 14, source_page_index: 1 }
  const changes = [{ box, original: '1 | ', text: '1 | 2 | ' }]
  assert.equal(rebase(box, changes).source_end, 18)
  const next = { ...box, index: 2, source_start: 14, source_end: 20 }
  assert.equal(rebase(next, changes).source_start, 18)
  assert.equal(rebase({ ...next, source_page_index: 2 }, changes).source_start, 14)
  assert.equal(rebase({ ...next, source_start: 11 }, changes).source_start, null)
})

test('a real local commit changes only the selected source range without repagination', async t => {
  const previews = []
  const requests = []
  const store = {
    currentBatchId: 'active',
    currentBatchRenderOutputStale: false,
    setBatchRenderOutputStale(value) { this.currentBatchRenderOutputStale = value },
  }
  const load = createLoader({
    '../i18n': { t: key => key },
    '../api/render': { renderApi: {
      batchA4: () => assert.fail('unexpected pagination'),
      batchMeasurePreview: async input => {
        assert.equal(input.break_beams_at_beat, false)
        previews.push(input.draft)
        requests.push(input)
        return { data: { svg: '<svg/>' } }
      },
    } },
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/settings': { useSettingsStore: () => ({ jianpuBreakBeamsAtBeat: true, polyphonyMode: 'flatten' }) },
    'naive-ui': { useMessage: () => ({ warning: assert.fail }) },
  })
  const { useMeasureJournal } = load('composables/useMeasureJournal.ts')
  const scope = effectScope()
  t.after(() => scope.stop())
  const text = ref('1 | 2 |')
  const inputs = {
    jianpuText: text, currentLayoutConfig: ref({ jianpu_break_beams_at_beat: false }), finalSvgFileId: ref('base'),
    finalSvgFileIds: ref(['base']), currentHistoryBatchId: () => null,
    isViewingFinal: ref(true), playbackPosition: ref({ tick: 9 }),
  }
  const session = scope.run(() => useMeasureJournal(inputs))
  const box = {
    part_index: 0, index: 1, source_page_index: 0, source_start: 4, source_end: 7,
    display_key: 'C', display_voices: 'preserve', display_accidentals: 'flat',
  }
  session.measureIndex.value = { fileId: 'base', boxes: [box] }
  await session.handleMeasureCommit({ box, original: '2 |', draft: '5 |' })
  assert.deepEqual(previews, ['5 |'])
  assert.equal(requests[0].applied_key, 'C')
  assert.equal(requests[0].applied_voices, 'preserve')
  assert.equal(requests[0].applied_accidentals, 'flat')
  await session.previewMeasureEdit({ box, original: '5 |', draft: '5 |' })
  assert.equal(requests[1].applied_voices, undefined)
  assert.equal(requests[1].applied_accidentals, undefined)
  assert.equal(requests[1].applied_key, undefined)
  assert.equal(text.value, '1 | 5 |')
  assert.equal(session.renderPlaybackPosition.value.tick, 9)
  assert.deepEqual(session.activeMeasureJournal.value.fileIds, ['base'])
  await session.handleMeasureCommit({ box, original: '5 |', draft: 'h5 |' })
  assert.equal(session.renderPlaybackPosition.value.tick, -1)
  assert.equal(text.value, '1 | h5 |')
  const saved = JSON.parse(JSON.stringify(session.measureJournal.value))
  saved.changes[0].previewSvg = ''
  session.measureJournal.value = saved
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(requests.length, 4)
  assert.equal(requests[3].applied_voices, 'preserve')
  assert.equal(requests[3].applied_accidentals, 'flat')
  assert.equal(session.visibleMeasureEdits.value[0].previewSvg, '<svg/>')
})

test('capture and restore preserve the actual textarea focus and selection', async () => {
  const start = source.indexOf('function captureMeasureEditorState(): void {')
  const end = source.indexOf('\nfunction cancelMeasureEdit', start)
  const compiled = ts.transpileModule(source.slice(start, end), {
    compilerOptions: { module: ts.ModuleKind.None, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const editor = { selectionStart: 0, selectionEnd: 0, selectionDirection: 'none', restoreFocus: false }
  const model = { value: editor }
  const document = { activeElement: null }
  const calls = []
  const textarea = {
    selectionStart: 3,
    selectionEnd: 5,
    selectionDirection: 'forward',
    focus() { document.activeElement = textarea },
    setSelectionRange(...args) { calls.push(args) },
  }
  const element = { value: textarea }
  const nextTick = (callback) => Promise.resolve().then(callback)
  const { capture, restore } = new Function(
    'measureEditor', 'measureTextareaRef', 'document', 'nextTick',
    `${compiled}\nreturn { capture: captureMeasureEditorState, restore: restoreMeasureEditorState }`,
  )(model, element, document, nextTick)

  textarea.focus()
  capture()
  document.activeElement = null
  await restore()
  assert.equal(editor.selectionStart, 3)
  assert.equal(editor.selectionEnd, 5)
  assert.equal(editor.selectionDirection, 'forward')
  assert.equal(document.activeElement, textarea)
  assert.deepEqual(calls, [[3, 5, 'forward']])
})

test('an unsaved edit keeps the last saved preview available on reopening history', () => {
  const compiled = ts.transpileModule(measureUtils.replaceAll('export function ', 'function '), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
  }).outputText.replace(/export\s*\{\s*\};?/g, '')
  const data = new Map()
  const storage = {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  }
  const { read, save } = new Function(
    'localStorage', `${compiled}; return { read: readMeasureJournal, save: saveMeasureJournal }`,
  )(storage)
  const batch = { fileIds: ['baseline'], baselineText: '1 |', changes: [{ previewSvg: '<svg />' }] }
  save(5, { ...batch, text: '2 |' }, 'saved')
  save(5, { ...batch, text: '3 |' })
  assert.equal(read(5, ['baseline'], '2 |').text, '2 |')
  assert.equal(read(5, ['baseline'], '3 |').changes[0].previewSvg, '')
  assert.equal(read(5, ['other-file'], '2 |'), null)
})

test('drafts with new layout are mounted in the rendered measure, never inside the text editor', () => {
  const editorStart = source.indexOf('v-if="measureEditor"')
  const editorEnd = source.indexOf('class="zoom-bar"', editorStart)
  const editor = source.slice(editorStart, editorEnd)
  assert.doesNotMatch(editor, /<svg|measure-draft-host|measure-draft-preview/)
  const drawing = readFileSync(new URL('../src/renderer/src/composables/useMeasureDrawing.ts', import.meta.url), 'utf8')
  assert.match(source, /return mountRow\(svg, row, local/)
  assert.match(drawing, /originals\[0\]!\.before\(overlay\)/)
  assert.match(source, /const undo = replaceMeasureDrawing\(editor\.box/)
})

test('two visible rows share a full draft, one source edit and one restored preview', async t => {
  const requests = []
  const store = { currentBatchId: 'a', setBatchRenderOutputStale() {} }
  const load = createLoader({
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../i18n': { t: key => key },
    'naive-ui': { useMessage: () => ({ warning: assert.fail }) },
    '../api/render': { renderApi: {
      batchA4: () => assert.fail('unexpected pagination'),
      batchMeasurePreview: async input => {
        requests.push(input)
        return { data: { svg: '<svg/>', voice_rows: 2 } }
      },
    } },
  })
  const { useMeasureJournal } = load('composables/useMeasureJournal.ts')
  const original = '1 2 & 3 4 |'
  const text = ref(original + ' 5 6 |')
  const scope = effectScope()
  t.after(() => scope.stop())
  const session = scope.run(() => useMeasureJournal({
    jianpuText: text, currentLayoutConfig: ref({}), finalSvgFileId: ref('base'),
    finalSvgFileIds: ref(['base']), currentHistoryBatchId: () => null,
    isViewingFinal: ref(true), playbackPosition: ref({ tick: 9 }),
  }))
  const top = { part_index: 0, index: 0, source_page_index: 0, source_start: 0,
    source_end: original.length, display_voices: 'preserve', display_key: 'C' }
  const bottom = { ...top, part_index: 1 }
  const next = { ...top, index: 1, source_start: original.length + 1, source_end: text.value.length }
  session.measureIndex.value = { fileId: 'base', boxes: [top, bottom, next] }
  const first = '1 2 & 3 4 5 |'
  await session.previewMeasureEdit({ box: bottom, original, draft: first })
  assert.equal(requests[0].voice_rows, 2)
  assert.equal(requests[0].applied_key, undefined)
  await session.handleMeasureCommit({ box: bottom, original, draft: first })
  const rebased = session.currentRenderMeasureBoxes.value
  assert.deepEqual(rebased.map(b => b.source_start), [0, 0, first.length + 1])
  const last = 'w0 & 3 4 5 |'
  await session.handleMeasureCommit({ box: rebased[0], original: first, draft: last })
  assert.equal(text.value, last + ' 5 6 |')
  assert.equal(session.measureJournal.value.changes.length, 1)
  assert.equal(session.measureJournal.value.changes[0].original, original)
  assert.equal(session.currentRenderMeasureBoxes.value[2].source_start, last.length + 1)
  const saved = JSON.parse(JSON.stringify(session.measureJournal.value))
  saved.changes[0].previewSvg = ''
  session.measureJournal.value = saved
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(requests.length, 4)
  assert.equal(requests[3].voice_rows, 2)
  assert.equal(requests[3].draft, last)
  await session.handleMeasureCommit({ box: session.currentRenderMeasureBoxes.value[1], original: last, draft: original })
  assert.equal(session.measureJournal.value, null)
  assert.equal(text.value, original + ' 5 6 |')
})

test('voice selection excludes separators, comments and closing barlines', () => {
  const { voiceSelection } = createLoader()('utils/measureVoices.ts')
  const text = '1 2  // 🌼 &\n &  5 6 & w0 :|'
  for (const [i, expected] of ['1 2', '5 6', 'w0'].entries()) {
    const { start, end } = voiceSelection(text, i)
    assert.equal(text.slice(start, end), expected)
  }
  assert.deepEqual(voiceSelection('1 2 |', 1), { start: 4, end: 4 })
})
