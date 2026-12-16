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

test('original score selection highlights only exact graphics, including standalone spans', async t => {
  const load = createLoader({ vue: { ...vue, onUnmounted() {} } })
  const { usePublicationFocus } = load('composables/preview/usePublicationFocus.ts')
  const current = new Set()
  const frames = []
  globalThis.document = { createElementNS: () => ({
    setAttribute(key, value) { this[key] = value }, addEventListener() {},
  }) }
  t.after(() => { delete globalThis.document })
  function graphic(role, id, x, classes = []) {
    return {
      id, x, children: [], contains: () => false,
      getAttribute: key => key === 'data-source-role' ? role : null,
      classList: {
        contains: name => classes.includes(name),
        add() { current.add(x) }, remove() { current.delete(x) },
      },
      closest: () => null, querySelectorAll: () => [],
    }
  }
  const anchor = graphic(null, 'p0|mark p0|7', 99, ['source-anchor'])
  const targets = [graphic('note', 'p0|7', 7), graphic('articulation', 'p0|mark', 10),
    graphic('articulation', 'p1|mark', 11), graphic('note', 'p0|7', 12, ['beam-line']),
    graphic('wedge', 'p0|span', 20), graphic('wedge', 'p0|span', 30),
    graphic('note', 'p0|a p0|b', 40), graphic('note', 'p0|a p0|b', 41),
    graphic('octave-dot', 'p0|a p0|b', 42), graphic('note', 'p0|chord', 50),
    graphic('octave-dot', 'p0|chord', 51), graphic('tie', 'p0|start p0|stop', 60),
    graphic('slur', 'p0|arc', 70)]
  const svg = {
    querySelectorAll(selector) {
      if (selector === '.source-anchor') return [anchor]
      if (selector === '.source-current') return [anchor, ...targets].filter(g => current.has(g.x))
      if (selector === '.source-flash-overlay') return [...frames]
      return targets
    },
    appendChild(rect) {
      rect.remove = () => frames.splice(frames.indexOf(rect), 1)
      frames.push(rect)
    },
  }
  const focus = usePublicationFocus({
    svgRoot: () => svg, svgLoadGate: { waitForLatest: async () => true },
    sourceIdsOf: el => el.id.split(' '), containerRef: {},
    targetBBox: el => ({ x: el.x, y: 0, width: 3, height: 4 }),
  })
  for (const [id, expected] of [['p0|mark', [10]], ['p0|7', [7]], ['p0|span', [20, 30]],
    ['p0|a', []], ['p0|chord', [50, 51]], ['p0|stop', [60]], ['p0|arc', [70]], ['missing', []]]) {
    assert.equal(await focus.highlightSource(id), expected.length > 0)
    assert.deepEqual([...current], expected)
    assert.deepEqual(frames.map(frame => Number(frame.x) + 1), expected)
  }
})

test('middle-button pan skips source lookup and resumes at release', t => {
  const { usePublicationLinks } = createLoader()('composables/usePublicationLinks.ts')
  const hits = []
  globalThis.document = { elementsFromPoint: () => [] }
  t.after(() => { delete globalThis.document })
  const links = usePublicationLinks({
    svgRoot: () => ({ querySelectorAll: () => [] }),
    zp: { scale: vue.ref(1) },
    eventToImagePoint: event => { hits.push(event.clientX); return { x: 0, y: 0 } },
    props: { sourceInteractionsEnabled: true },
  })
  links.sourceLinkHover.value = true
  links.handleScoreMouseMove({ buttons: 4, ctrlKey: true, clientX: 10 })
  links.onKeyDown({ ctrlKey: true, key: 'Control' })
  links.handleScoreMouseMove({ buttons: 5, metaKey: true, clientX: 20 })
  assert.equal(links.sourceLinkHover.value, false)
  assert.deepEqual(hits, [])
  links.handleScoreMouseMove({ buttons: 0, ctrlKey: true, clientX: 30 })
  assert.deepEqual(hits, [30])
  links.resetScorePointer()
  links.onKeyDown({ ctrlKey: true, key: 'Control' })
  assert.deepEqual(hits, [30])
})

test('Ctrl click covers both wedge strokes and empty frame space without stealing a note', t => {
  const { usePublicationLinks } = createLoader()('composables/usePublicationLinks.ts')
  const matrix = { inverse: () => ({ multiply: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }) }) }
  function glyph(role, id, x, y, width, height) {
    return {
      getAttribute: key => ({ 'data-source-role': role, 'data-source-ids': id, x1: x, x2: x + width })[key],
      getBBox: () => ({ x, y, width, height }), getScreenCTM: () => matrix,
      closest: () => null, matches: () => false,
    }
  }
  const top = glyph('wedge', 'p2|a', 10, 10, 100, 6)
  const bottom = glyph('wedge', 'p2|a', 10, 16, 100, 6)
  top.nextElementSibling = bottom
  bottom.previousElementSibling = top
  bottom.nextElementSibling = glyph('wedge', 'p2|b', 10, 50, 100, 6)
  const note = glyph('note', 'p2|note', 35, 12, 5, 6)
  const arc = glyph('slur', 'p2|arc', 10, 70, 100, 10)
  const svg = {
    querySelectorAll: s => s.includes('.source-anchor') ? [note] : s.includes('wedge') ? [top, bottom, arc] : [],
    getScreenCTM: () => matrix, appendChild() {},
  }
  let frame, selected
  globalThis.document = {
    elementsFromPoint: () => [],
    createElementNS() { frame = {}; return { setAttribute: (key, value) => { frame[key] = value } } },
  }
  t.after(() => { delete globalThis.document })
  const links = usePublicationLinks({
    svgRoot: () => svg, zp: { scale: vue.ref(6) }, eventToImagePoint: e => e,
    props: { sourceInteractionsEnabled: true }, emit: (_, id) => { selected = id },
  })
  for (const [x, y, expected] of [[9, 9, 'p2|a'], [100, 16, 'p2|a'], [111, 23, 'p2|a'],
    [36, 14, 'p2|note'], [60, 75, 'p2|arc'], [60, 34, null]]) {
    const event = { x, y, ctrlKey: true, button: 0, preventDefault() {}, stopPropagation() {} }
    links.handleScoreMouseMove(event)
    assert.equal(links.sourceLinkHover.value, !!expected)
    links.handleScoreClick(event)
    assert.equal(selected, expected)
    if (expected === 'p2|a') assert.deepEqual([frame.y, frame.height], ['8.5', '15'])
  }
})
