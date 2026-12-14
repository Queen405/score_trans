import assert from 'node:assert/strict'
import test from 'node:test'
import * as vue from 'vue'
import { createLoader } from './lib/load-source.mjs'

function navigation(page, visits) {
  const store = {
    currentBatchPages: [{ id: 'first' }, { id: 'second' }],
    selectPageById(id) { page.value = this.currentBatchPages.findIndex(p => p.id === id) },
  }
  const load = createLoader({
    vue: { ...vue, watch() {}, onUnmounted() {} },
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/syntaxDiagnostics': { useSyntaxDiagnosticsStore: () => ({}) },
    '../api/files': {}, '../api/render': {}, '../i18n': { t: key => key },
    './useViewPersistence': {}, 'naive-ui': { useMessage: () => ({ info() {} }) },
  })
  const nav = load('composables/useWorkspaceNavigation.ts').useWorkspaceNavigation({
    publication: {}, journal: {}, currentBatchLocalIndex: page,
    selectedSourceId: vue.ref(''), selectedGlyphId: vue.ref(''),
  })
  nav.originalPreviewRef.value = {
    async locateSource(id) { visits.push([page.value, id]); return true },
  }
  return nav
}

test('Ctrl-click and hover use the mark page even with a nearby digit and repeated ids', async t => {
  const page = vue.ref(0)
  const visits = []
  const nav = navigation(page, visits)
  const load = createLoader()
  const { usePublicationLinks } = load('composables/usePublicationLinks.ts')
  const parent = {
    classList: { contains: () => true },
    getAttribute: key => key === 'data-source-role-note' ? 'p1|s1:i4' : null,
  }
  const identity = { inverse: () => ({ multiply: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }) }) }
  const glyph = (role, id, x) => ({
    getAttribute: key => ({ 'data-source-role': role, 'data-source-ids': id })[key],
    closest: () => parent, matches: selector => selector.includes('.performance-mark'),
    getBBox: () => ({ x, y: 0, width: 4, height: 4 }),
    getScreenCTM: () => identity,
  })
  let mark = glyph('ornament', 's1:i2', 5)
  const digit = glyph('note', 's1:i4', 0)
  const svg = {
    querySelectorAll: selector => selector.includes('.source-anchor') ? [digit, mark] : [],
    getScreenCTM: () => identity, appendChild() {},
  }
  globalThis.document = { elementsFromPoint: () => [], createElementNS: () => ({ setAttribute() {} }) }
  t.after(() => { delete globalThis.document })
  let pending
  const links = usePublicationLinks({
    svgRoot: () => svg, zp: { scale: vue.ref(1) },
    eventToImagePoint: () => ({ x: 6, y: 2 }),
    props: { sourceInteractionsEnabled: true },
    emit: (_, id) => { pending = nav.handleLocateSourceFromRender(id) },
  })
  const event = { ctrlKey: true, button: 0, preventDefault() {}, stopPropagation() {} }
  links.handleScoreMouseMove(event)
  assert.equal(links.sourceLinkHover.value, true)
  links.handleScoreClick(event)
  await pending
  assert.deepEqual(visits, [[1, 's1:i2']])
  mark = glyph('ornament', null, 5)
  links.handleScoreClick(event)
  await pending
  assert.equal(links.sourceLinkHover.value, false)
  assert.deepEqual(visits, [[1, 's1:i2']])
  await nav.handleLocateSourceFromRender('p0|s1:i2')
  assert.deepEqual(visits, [[1, 's1:i2'], [0, 's1:i2']])
})

test('leaving the editor forgets the pointer even when Ctrl is pressed again', t => {
  const listeners = {}
  globalThis.window = { addEventListener(key, fn) { listeners[key] = fn } }
  t.after(() => { delete globalThis.window })
  const load = createLoader({ vue: { ...vue, onMounted: fn => fn(), onUnmounted() {} } })
  const { useEditorLinks } = load('composables/editor/useEditorLinks.ts')
  const sourceAnchors = [{ start_utf16: 0, end_utf16: 2, source_id: 'p1|s1:i10', role: 'ornament' }]
  const textarea = { getBoundingClientRect: () => ({ left: 0, top: 0 }), scrollLeft: 0, scrollTop: 0 }
  const viewport = { textareaRef: vue.ref(textarea), editorMetrics: vue.ref({ paddingTop: 0, paddingLeft: 0, charWidth: 10, lineHeight: 16 }) }
  const links = useEditorLinks({ modelValue: '^l 1', sourceAnchors }, () => {}, viewport, () => {})
  links.handleEditorMouseMove({ clientX: 5, clientY: 8, ctrlKey: true })
  assert.equal(links.ctrlHoverAnchor.value.source_id, 'p1|s1:i10')
  listeners.keyup({ key: 'Control' })
  listeners.keydown({ key: 'Control' })
  assert.ok(links.ctrlHoverAnchor.value)
  links.clearCtrlHover()
  listeners.keydown({ key: 'Control' })
  assert.equal(links.ctrlHoverAnchor.value, null)
})
