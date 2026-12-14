import assert from 'node:assert/strict'
import test from 'node:test'
import * as vue from 'vue'
import { createLoader } from './lib/load-source.mjs'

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
