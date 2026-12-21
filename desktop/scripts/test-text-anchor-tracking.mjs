import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import ts from 'typescript'

const sourceUrl = new URL(
  '../src/renderer/src/utils/textAnchorTracking.ts',
  import.meta.url,
)
const diffSourceUrl = new URL(
  '../src/renderer/src/utils/textDiff.ts',
  import.meta.url,
)
const diffSource = await readFile(diffSourceUrl, 'utf8')
const diffJavascript = ts.transpileModule(diffSource, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText
const diffModuleUrl = `data:text/javascript;base64,${Buffer.from(diffJavascript).toString('base64')}`
const source = (await readFile(sourceUrl, 'utf8')).replace(
  "from './textDiff'",
  `from '${diffModuleUrl}'`,
)
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText
const moduleUrl = `data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`
const { reconcileRekeyedTextAnchors, reconcileTextAnchors, trackTextAnchors } = await import(moduleUrl)

const selectionSourceUrl = new URL(
  '../src/renderer/src/utils/sourceAnchorSelection.ts',
  import.meta.url,
)
const selectionSource = await readFile(selectionSourceUrl, 'utf8')
const selectionJavascript = ts.transpileModule(selectionSource, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText
const selectionModuleUrl = `data:text/javascript;base64,${Buffer.from(selectionJavascript).toString('base64')}`
const { nearestSourceHitCandidate, pageScopedEditorAnchors, transformSourceHitBox, sourceAnchorRange, sourceNoteAnchorAtOffset, sourceNoteAnchorNearOffset, scopedPublicationNoteSourceId, textOffsetAtLineColumn } = await import(selectionModuleUrl)

const pageSourceUrl = new URL(
  '../src/renderer/src/utils/jianpuPageSections.ts',
  import.meta.url,
)
const syntaxSourceUrl = new URL(
  '../src/renderer/src/utils/jianpuSyntax.ts',
  import.meta.url,
)
const syntaxJavascript = ts.transpileModule(await readFile(syntaxSourceUrl, 'utf8'), {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText
const syntaxModuleUrl = `data:text/javascript;base64,${Buffer.from(syntaxJavascript).toString('base64')}`
const pageJavascript = ts.transpileModule(
  (await readFile(pageSourceUrl, 'utf8')).replace(
    "from './jianpuSyntax'",
    `from '${syntaxModuleUrl}'`,
  ),
  {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText
const pageUtils = await import(
  `data:text/javascript;base64,${Buffer.from(pageJavascript).toString('base64')}`,
)

const anchor = (source_id, start_utf16, end_utf16) => ({
  source_id,
  start_utf16,
  end_utf16,
  role: 'note',
  valid: true,
})

test('edit before anchors shifts UTF-16 ranges', () => {
  const result = trackTextAnchors('1 2', '标题 1 2', [anchor('s1:i1', 0, 1)])
  assert.deepEqual(result.anchors[0], anchor('s1:i1', 3, 4))
})

test('single-token pitch replacement retains provenance', () => {
  const result = trackTextAnchors('1 3 5', '1 4 5', [anchor('s1:i2', 2, 3)])
  assert.equal(result.anchors[0].valid, true)
  assert.equal(result.anchors[0].start_utf16, 2)
  assert.equal(result.anchors[0].end_utf16, 3)
})

test('rekey mapping retains note and accidental anchors across length changes', () => {
  const before = '1=D\n6 b7, |'
  const after = '1=D\n7 #1 |'
  const noteStart = before.indexOf('6')
  const accidentalStart = before.indexOf('b7')
  const accidentalAfter = after.indexOf('#1')
  const result = reconcileRekeyedTextAnchors(
    [
      anchor('note-1', noteStart, noteStart + 1),
      { ...anchor('acc-1', accidentalStart, accidentalStart + 1), role: 'accidental' },
    ],
    [
      {
        role: 'pitch', old_start_utf16: noteStart, old_end_utf16: noteStart + 1,
        new_start_utf16: after.indexOf('7'), new_end_utf16: after.indexOf('7') + 1,
      },
      {
        role: 'note', old_start_utf16: noteStart, old_end_utf16: noteStart + 1,
        new_start_utf16: after.indexOf('7'), new_end_utf16: after.indexOf('7') + 1,
      },
      {
        role: 'pitch', old_start_utf16: accidentalStart, old_end_utf16: accidentalStart + 2,
        new_start_utf16: accidentalAfter, new_end_utf16: accidentalAfter + 2,
      },
      {
        role: 'accidental', old_start_utf16: accidentalStart, old_end_utf16: accidentalStart + 1,
        new_start_utf16: accidentalAfter, new_end_utf16: accidentalAfter + 1,
      },
      {
        role: 'note', old_start_utf16: accidentalStart + 1, old_end_utf16: accidentalStart + 2,
        new_start_utf16: accidentalAfter + 1, new_end_utf16: accidentalAfter + 2,
      },
    ],
  )

  assert.deepEqual(result.anchors.map((item) => [item.valid, item.start_utf16, item.end_utf16]), [
    [true, after.indexOf('7'), after.indexOf('7') + 1],
    [true, accidentalAfter, accidentalAfter + 1],
  ])
})

test('rekey mapping shifts unchanged anchors after a rewritten pitch', () => {
  const before = '1=D\n1 b7, (1) |'
  const after = '1=D\n1 #1 (1) |'
  const oldPitch = before.indexOf('b7')
  const newPitch = after.indexOf('#1')
  const oldSlur = before.indexOf('(')
  const result = reconcileRekeyedTextAnchors(
    [anchor('slur-1', oldSlur, oldSlur + 1)],
    [{
      role: 'pitch',
      old_start_utf16: oldPitch,
      old_end_utf16: oldPitch + 3,
      new_start_utf16: newPitch,
      new_end_utf16: newPitch + 2,
    }],
  )

  assert.deepEqual(result.anchors[0], {
    ...anchor('slur-1', after.indexOf('('), after.indexOf('(') + 1),
  })
})

test('rekey mapping rebases a second-page anchor through its page body offset', () => {
  const before = pageUtils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n1 2 |' },
    { inputFileName: 'p2.png', jianpuText: '1=G\n7 1 |' },
  ])
  const after = pageUtils.composeJianpuPageText([
    { inputFileName: 'p1.png', jianpuText: '1=C\n1 2 |' },
    { inputFileName: 'p2.png', jianpuText: '1=A\n5 6 |' },
  ])
  const beforeSections = pageUtils.parseJianpuPageSections(before)
  const afterSections = pageUtils.parseJianpuPageSections(after)
  const beforeOffset = pageUtils.jianpuPageSectionBodyOffset(before, beforeSections, 1)
  const afterOffset = pageUtils.jianpuPageSectionBodyOffset(after, afterSections, 1)
  const oldNote = beforeOffset + before.slice(beforeOffset).indexOf('7')
  const newNote = afterOffset + after.slice(afterOffset).indexOf('5')
  const result = reconcileRekeyedTextAnchors(
    [anchor('page-2-note', oldNote, oldNote + 1)],
    [{
      role: 'note',
      old_start_utf16: oldNote,
      old_end_utf16: oldNote + 1,
      new_start_utf16: newNote,
      new_end_utf16: newNote + 1,
    }],
  )
  const local = result.anchors[0]
  assert.deepEqual(local, anchor('page-2-note', newNote, newNote + 1))
  assert.equal(after.slice(local.start_utf16, local.end_utf16), '5')
})

test('cross-token replacement invalidates every affected anchor', () => {
  const result = trackTextAnchors(
    '1 3 5',
    '1 6',
    [anchor('s1:i2', 2, 3), anchor('s1:i3', 4, 5)],
  )
  assert.deepEqual(result.anchors.map((item) => item.valid), [false, false])
  assert.deepEqual(result.invalidatedSourceIds, ['s1:i2', 's1:i3'])
})

test('deleting the complete mapped token invalidates its anchor', () => {
  const result = trackTextAnchors('1 3 5', '1  5', [anchor('s1:i2', 2, 3)])
  assert.equal(result.anchors[0].valid, false)
})

test('pasting multiple tokens into one mapped token invalidates its anchor', () => {
  const result = trackTextAnchors('1 3 5', '1 4 6 5', [anchor('s1:i2', 2, 3)])
  assert.equal(result.anchors[0].valid, false)
})

test('baseline reconciliation uses UTF-16 offsets around astral characters', () => {
  const result = reconcileTextAnchors(
    '😀 1 2',
    '😀 标题 1 2',
    [anchor('s1:i1', 3, 4)],
  )

  assert.equal(result.reconciled, true)
  assert.deepEqual(result.anchors[0], anchor('s1:i1', 6, 7))
})

test('restoring baseline text revalidates a previously invalid anchor', () => {
  const baselineAnchors = [anchor('s1:i2', 2, 3)]
  const deleted = reconcileTextAnchors('1 3 5', '1  5', baselineAnchors)
  const restored = reconcileTextAnchors('1 3 5', '1 3 5', baselineAnchors, deleted.anchors)

  assert.equal(deleted.anchors[0].valid, false)
  assert.deepEqual(restored.anchors[0], baselineAnchors[0])
})

test('separate baseline edits preserve anchors between edited ranges', () => {
  const result = reconcileTextAnchors(
    '1 2 3 4 5',
    '1 7 3 8 5',
    [
      anchor('s1:i2', 2, 3),
      anchor('s1:i3', 4, 5),
      anchor('s1:i4', 6, 7),
    ],
  )

  assert.deepEqual(result.anchors.map((item) => item.valid), [true, true, true])
  assert.deepEqual(result.anchors[1], anchor('s1:i3', 4, 5))
})

test('diff distance overflow preserves the previous anchor state', () => {
  const baselineAnchors = [anchor('s1:i1', 0, 1)]
  const previous = [{ ...baselineAnchors[0], valid: false }]
  const result = reconcileTextAnchors(
    'a'.repeat(2100),
    'b'.repeat(2100),
    baselineAnchors,
    previous,
  )

  assert.equal(result.reconciled, false)
  assert.deepEqual(result.anchors, previous)
})

test('shared source elements select their complete range in one part', () => {
  const text = [
    '// @part 1 name="高音"',
    '1=C',
    '4/4',
    '(1 2) |',
    '// @part 2 name="低音"',
    '1=C',
    '4/4',
    '5 |',
  ].join('\n')
  const open = text.indexOf('(')
  const close = text.indexOf(')')

  assert.deepEqual(
    sourceAnchorRange([
      anchor('s1:i30', open, open + 1),
      anchor('s1:i30', close, close + 1),
    ], text),
    { start: open, end: close + 1 },
  )
})

test('editor resolves valid note and rest anchors', () => {
  const anchors = [
    anchor('note-1', 2, 3),
    { ...anchor('rest-1', 4, 5), role: 'rest' },
    { ...anchor('note-2', 7, 8), valid: false },
  ]
  assert.equal(sourceNoteAnchorAtOffset(anchors, 2)?.source_id, 'note-1')
  assert.equal(sourceNoteAnchorAtOffset(anchors, 4)?.source_id, 'rest-1')
  assert.equal(sourceNoteAnchorAtOffset(anchors, 7), null)
})

test('note hit targets include adjacent whitespace without crossing tokens', () => {
  const text = '1 2 3'
  const anchors = [anchor('note-1', 0, 1), anchor('note-2', 2, 3), anchor('note-3', 4, 5)]
  assert.equal(sourceNoteAnchorNearOffset(anchors, text, 1, 0.2)?.source_id, 'note-1')
  assert.equal(sourceNoteAnchorNearOffset(anchors, text, 1, 0.8)?.source_id, 'note-2')
  assert.equal(sourceNoteAnchorNearOffset(anchors, text, 3, 0.2)?.source_id, 'note-2')
  assert.equal(sourceNoteAnchorNearOffset(anchors, text, 3, 0.8)?.source_id, 'note-3')
  assert.equal(sourceNoteAnchorNearOffset(anchors, text, 2)?.source_id, 'note-2')
  const padded = 'q1 2 '
  assert.equal(sourceNoteAnchorNearOffset([anchor('note-1', 1, 2)], padded, 0), null)
  assert.equal(sourceNoteAnchorNearOffset([anchor('note-1', 1, 2)], padded, 1)?.source_id, 'note-1')
  assert.equal(sourceNoteAnchorNearOffset([anchor('note-1', 1, 2)], padded, 2)?.source_id, 'note-1')
  assert.equal(sourceNoteAnchorNearOffset([anchor('note-1', 1, 2)], ' 1', 0)?.source_id, 'note-1')
})

test('editor anchors from every source page retain their page and global text offsets', () => {
  const anchors = pageScopedEditorAnchors([
    { pageIndex: 0, bodyOffset: 12, anchors: [anchor('s1:i1', 2, 3)] },
    { pageIndex: 1, bodyOffset: 48, anchors: [anchor('s1:i2', 4, 5)] },
  ])
  assert.deepEqual(anchors.map((item) => [item.source_id, item.start_utf16, item.end_utf16]), [
    ['p0|s1:i1', 14, 15],
    ['p1|s1:i2', 52, 53],
  ])
})

test('rendered note glyphs inherit the parent source page without double prefixing', () => {
  assert.equal(scopedPublicationNoteSourceId('s1:i20', 'p2|s1:i19'), 'p2|s1:i20')
  assert.equal(scopedPublicationNoteSourceId('p2|s1:i20', 'p2|s1:i19'), 'p2|s1:i20')
  assert.equal(scopedPublicationNoteSourceId(undefined, 'p1|s1:i19'), 'p1|s1:i19')
})

test('rendered multi-part hit areas follow individual note glyphs instead of chord height', () => {
  const upper = { value: 'upper', box: { x: 40, y: 20, width: 9, height: 15 } }
  const lowerTop = { value: 'lower-top', box: { x: 40, y: 100, width: 8, height: 10 } }
  const lowerBottom = { value: 'lower-bottom', box: { x: 40, y: 128, width: 8, height: 10 } }
  const candidates = [upper, lowerTop, lowerBottom]

  assert.equal(nearestSourceHitCandidate(candidates, { x: 43, y: 39 }, 5)?.value, 'upper')
  assert.equal(nearestSourceHitCandidate(candidates, { x: 43, y: 112 }, 5)?.value, 'lower-top')
  assert.equal(nearestSourceHitCandidate(candidates, { x: 43, y: 125 }, 5)?.value, 'lower-bottom')
  assert.equal(nearestSourceHitCandidate(candidates, { x: 43, y: 75 }, 5), null)
})

test('source hit boxes preserve nested SVG matrix transforms', () => {
  const pageMatrix = { a: 0.88, b: 0, c: 0, d: 0.88, e: 12, f: 20 }
  const transformed = transformSourceHitBox(
    { x: 84.2952, y: 279.87432, width: 8.6108, height: 13.34608 },
    pageMatrix,
  )

  assert.ok(Math.abs(transformed.x - (84.2952 * 0.88 + 12)) < 1e-9)
  assert.ok(Math.abs(transformed.y - (279.87432 * 0.88 + 20)) < 1e-9)
  assert.ok(Math.abs(transformed.width - 8.6108 * 0.88) < 1e-9)
  assert.ok(Math.abs(transformed.height - 13.34608 * 0.88) < 1e-9)
})

test('editor line and column map to UTF-16 offsets', () => {
  const text = '标题\n1 2 |\n😀 3'
  assert.equal(textOffsetAtLineColumn(text, 1, 2), text.indexOf('2'))
  assert.equal(textOffsetAtLineColumn(text, 2, 1), text.indexOf('😀 3') + 1)
  assert.equal(textOffsetAtLineColumn(text, 9, 0), null)
})

test('shared source selection never spans different parts', () => {
  const text = [
    '// @part 1 name="高音"',
    '1=C',
    '4/4',
    '1 |',
    '// @part 2 name="低音"',
    '1=C',
    '4/4',
    '5 |',
  ].join('\n')
  const first = text.indexOf('1 |')
  const second = text.indexOf('5 |')

  assert.deepEqual(
    sourceAnchorRange([
      anchor('collision', first, first + 1),
      anchor('collision', second, second + 1),
    ], text),
    { start: first, end: first + 1 },
  )
})

test('every character of a mark resolves its own scoped source, never a nearby digit', () => {
  for (const role of ['ornament', 'articulation', 'technical', 'dynamic', 'wedge', 'octave-shift', 'tie', 'slur', 'augmentation_dot', 'accidental']) {
    const mark = { ...anchor('p4|s1:i2', 0, 2), role }
    const anchors = [mark, anchor('p4|s1:i3', 3, 4)]
    for (const offset of [0, 1]) {
      assert.equal(sourceNoteAnchorNearOffset(anchors, '^l 5', offset), mark)
    }
    mark.valid = false
    assert.equal(sourceNoteAnchorNearOffset(anchors, '^l 5', 1), null)
  }
})
