import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import ts from 'typescript'
import { fileURLToPath } from 'node:url'

function compile(relative) {
  const file = fileURLToPath(new URL(`../src/renderer/src/${relative}`, import.meta.url))
  return ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
    fileName: file,
  }).outputText
}

const source = compile('utils/inlineScoreGeometry.ts')
const {
  contentViewBox,
  measureOverlayStyle,
  measureEditorStyle,
} = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)

test('contentViewBox pads the rendered content on every side', () => {
  assert.deepEqual(contentViewBox({ x: 20, y: 30, width: 400, height: 120 }, 12), {
    x: 8,
    y: 18,
    width: 424,
    height: 144,
  })
  assert.deepEqual(contentViewBox({ x: 0, y: 0, width: 10, height: 10 }, -5), {
    x: 0,
    y: 0,
    width: 10,
    height: 10,
  })
})

test('measureOverlayStyle maps scene units onto the rendered width', () => {
  const viewBox = { x: 8, y: 18, width: 424, height: 144 }
  assert.deepEqual(
    measureOverlayStyle({ x: 20, y: 30, width: 100, height: 40 }, viewBox, 848),
    {
      left: '24px',
      top: '24px',
      width: '200px',
      height: '80px',
    },
  )
})

test('measureOverlayStyle is inert until the score has a layout box', () => {
  const viewBox = { x: 0, y: 0, width: 400, height: 200 }
  const empty = { left: '0px', top: '0px', width: '0px', height: '0px' }
  assert.deepEqual(measureOverlayStyle({ x: 0, y: 0, width: 10, height: 10 }, viewBox, 0), empty)
  assert.deepEqual(measureOverlayStyle({ x: 0, y: 0, width: 10, height: 10 }, { ...viewBox, width: 0 }, 400), empty)
})

test('measureOverlayStyle clamps annotations that extend past the fitted viewBox', () => {
  const viewBox = { x: 10, y: 20, width: 200, height: 100 }
  assert.deepEqual(
    measureOverlayStyle({ x: 10, y: 6, width: 100, height: 80 }, viewBox, 400),
    {
      left: '0px',
      top: '0px',
      width: '200px',
      height: '132px',
    },
  )
})

test('measureEditorStyle keeps the editor inside the score and above a minimum size', () => {
  const viewBox = { x: 0, y: 0, width: 400, height: 200 }
  const style = measureEditorStyle(
    { x: 360, y: 10, width: 30, height: 40 },
    viewBox,
    400,
    { minWidth: 160, minHeight: 80, padding: 4 },
  )
  assert.equal(style.width, '160px')
  assert.equal(style.height, '80px')
  assert.equal(style.left, '236px')
  assert.equal(style.top, '10px')
})

test('measureEditorStyle clamps a tall editor at the bottom edge', () => {
  const viewBox = { x: 0, y: 0, width: 400, height: 200 }
  const style = measureEditorStyle(
    { x: 20, y: 170, width: 100, height: 40 },
    viewBox,
    400,
    { minWidth: 120, minHeight: 100, padding: 4 },
  )
  assert.equal(style.top, '96px')
  assert.equal(style.height, '100px')
})
