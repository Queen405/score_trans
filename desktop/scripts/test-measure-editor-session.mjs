import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

const source = readFileSync(new URL('../src/renderer/src/components/PublicationPreview.vue', import.meta.url), 'utf8')
function loadCommit() {
  const start = source.indexOf('function commitMeasureEdit(): void {')
  const end = source.indexOf('\nfunction handleMeasureEditorFocusOut', start)
  assert.ok(start >= 0 && end > start)
  const compiled = ts.transpileModule(source.slice(start, end), {
    compilerOptions: { module: ts.ModuleKind.None, target: ts.ScriptTarget.ES2022 },
  }).outputText
  return new Function('measureEditor', 'measureDraft', 'captureMeasureEditorState', 'emit', `function restoreMeasureEditorState() {}
function restoreMeasureGroup() {}
return ${compiled}`)
}
function session() {
  return { box: { source_start: 10, source_end: 20 }, original: '1', pendingDraft: null, preserveOnNextBoxes: false }
}

test('measure commit keeps the editor and reports render failure without losing draft', () => {
  const editor = session()
  const draft = { value: '2' }
  const model = { value: editor }
  let emitted
  const commit = loadCommit()(model, draft, () => undefined, (_event, payload) => { emitted = payload })
  commit()
  assert.equal(model.value, editor)
  assert.equal(draft.value, '2')
  assert.equal(editor.pendingDraft, '2')
  emitted.onSettled(false)
  assert.equal(model.value, editor)
  assert.equal(editor.pendingDraft, null)
  assert.equal(editor.original, '1')
  assert.equal(draft.value, '2')
})

test('successful measure commit advances the original baseline and preserves the next layout update', () => {
  const editor = session()
  const draft = { value: '2' }
  const model = { value: editor }
  let emitted
  const commit = loadCommit()(model, draft, () => undefined, (_event, payload) => { emitted = payload })
  commit()
  emitted.onSettled(true)
  assert.equal(editor.original, '2')
  assert.equal(editor.pendingDraft, null)
  assert.equal(editor.preserveOnNextBoxes, true)
  assert.equal(model.value, editor)
})

test('unchanged or pending edits do not close the editor or emit duplicates', () => {
  const editor = session()
  const model = { value: editor }
  const draft = { value: '1' }
  let calls = 0
  const commit = loadCommit()(model, draft, () => undefined, () => { calls++ })
  commit()
  assert.equal(calls, 0)
  assert.equal(model.value, editor)
  draft.value = '2'
  editor.pendingDraft = '2'
  commit()
  assert.equal(calls, 0)
  assert.equal(model.value, editor)
})

test('SVG loading and measure-box updates preserve active sessions', () => {
  assert.ok(source.includes('const preserveEditor = editor !== null && ('))
  assert.match(source, /isLocalMeasureUpdate\(canonicalSvg, safeSvg, key\)/)
  assert.match(source, /current\.replaceWith\(document\.importNode\(updated, true\)\)/)
})

test('parent renders the candidate before committing the text or replacing the displayed page', () => {
  const view = readFileSync(new URL('../src/renderer/src/views/ConvertView.vue', import.meta.url), 'utf8')
  const commit = view.slice(view.indexOf('async function handleMeasureCommit'), view.indexOf('async function resetAll'))
  assert.match(commit, /await requireData\(publicationRender\.batchA4.*\n[\s\S]+jianpuText.value = text/)
  assert.match(commit, /if \(!accepted\) payload\.onSettled\?\.\(false\)/)
})

test('capture and restore preserve the actual textarea focus and selection', async () => {
  const start = source.indexOf('function captureMeasureEditorState(): void {')
  const end = source.indexOf('\nfunction cancelMeasureEdit', start)
  const compiled = ts.transpileModule(source.slice(start, end), {
    compilerOptions: { module: ts.ModuleKind.None, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const editor = session()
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
