import assert from 'node:assert/strict'
import test from 'node:test'
import { createRequire } from 'node:module'
import { createLoader } from './lib/load-source.mjs'

const { ref, reactive } = createRequire(import.meta.url)('vue')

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
