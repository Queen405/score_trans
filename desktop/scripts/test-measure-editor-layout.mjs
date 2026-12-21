import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

function compile(name) {
  const path = new URL('../src/renderer/src/utils/' + name + '.ts', import.meta.url)
  return ts.transpileModule(readFileSync(path, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
}

const url = source => 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
const { measureEditorLayout, measureEditorTokens } = await import(url(
  compile('measureEditor').replace("'./jianpuSyntax'", "'" + url(compile('jianpuSyntax')) + "'"),
))

const host = { width: 827, height: 893 }
const popup = { width: 242, height: 32 }
// The bass staff in a dense two-part system occupies the bottom half of the hit area.
const slot = { left: 264, right: 385, top: 316, bottom: 419 }
const ink = { top: 373, bottom: 411 }

test('highlighting keeps the exact source, including invalid input, whitespace and newlines', () => {
  const cases = [
    'q5,, q5, q6, q4, |', 'q[1+3+5] $123$ 0 |', " \t(1' 2)  // note\n\n3,  4\n",
    '1 2 & q3 q4 |\n/L: 我 们 /\n', '<script> // 中文', 'q[1+', '',
  ]
  for (const text of cases) {
    assert.equal(measureEditorTokens(text).map(item => item.text).join(''), text)
  }
  const kinds = text => measureEditorTokens(text).filter(t => t.type !== 'plain').map(t => t.type)
  assert.deepEqual(kinds('q5,, |'), ['duration', 'note', 'octave', 'barline'])
  assert.deepEqual(kinds('qs1 qf2 tqs3 tqf4'), ['note', 'note', 'note', 'note'])
})

test('the frame follows the visible staff and the toolbar clears the next row label', () => {
  const label = { left: 248, right: 260, top: 455, bottom: 464 }
  const { left, top, selection } = measureEditorLayout(host, popup, slot, ink, [label])
  assert.equal(left + popup.width / 2, (slot.left + slot.right) / 2)
  assert.equal(selection.left, slot.left)
  assert.equal(selection.width, slot.right - slot.left)
  assert.ok(selection.top > slot.top && selection.top < ink.top)
  assert.ok(selection.top + selection.height > ink.bottom)
  assert.ok(top > selection.top + selection.height)
  assert.ok(top + popup.height < label.top)
})

test('only overlapping columns affect placement, including after the editor grows', () => {
  const near = { left: 145, right: 178, top: 428, bottom: 458 }
  assert.ok(measureEditorLayout(host, popup, slot, ink, [near]).top > ink.bottom)
  const wide = { width: 416, height: 32 }
  const above = measureEditorLayout(host, wide, slot, ink, [near])
  assert.ok(above.top + wide.height < ink.top)
  const multiline = { width: 242, height: 102 }
  const label = { ...near, left: 314, right: 370, top: 475 }
  assert.ok(measureEditorLayout(host, multiline, slot, ink, [label]).top + multiline.height < ink.top)
})

test('a tall editor stays clear of the selected notes when the roomier gap ends at the viewport edge', () => {
  const viewport = { width: 410, height: 240 }
  const editor = { width: 206, height: 74 }
  const lower = { left: 30, right: 220, top: 152, bottom: 192 }
  const upper = { left: 30, right: 220, top: 48, bottom: 88 }
  const middle = { left: 30, right: 220, top: 94, bottom: 146 }
  const atBottom = measureEditorLayout(viewport, editor, lower, lower, [middle])
  const atTop = measureEditorLayout(viewport, editor, upper, upper, [middle])
  assert.ok(atBottom.top + editor.height < lower.top)
  assert.ok(atTop.top > upper.bottom)
})

test('zoom and pan at viewport edges keep the full editor and actions in reach', () => {
  for (const x of [-500, 0, 430, 900]) {
    for (const y of [-240, 12, 860, 1000]) {
      const box = { left: x, right: x + 105, top: y, bottom: y + 55 }
      const placed = measureEditorLayout(host, popup, box, box, [])
      assert.ok(placed.top >= 8 && placed.top + popup.height <= host.height - 8)
      assert.ok(placed.left >= 8 && placed.left + popup.width <= host.width - 8)
    }
  }
})
