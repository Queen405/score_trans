import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const here = path.dirname(fileURLToPath(import.meta.url))
const sourcePath = path.resolve(here, '../src/renderer/src/utils/zoomFit.ts')
const compiled = ts.transpileModule(fs.readFileSync(sourcePath, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  fileName: sourcePath,
}).outputText
const { calculateZoomFit } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
)

const zoomPanSource = fs.readFileSync(
  path.resolve(here, '../src/renderer/src/composables/useZoomPan.ts'),
  'utf8',
)
const require = createRequire(import.meta.url)
const { ref } = require('vue')
const compiledZoomPan = ts.transpileModule(zoomPanSource, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const publicationSource = fs.readFileSync(
  path.resolve(here, '../src/renderer/src/components/PublicationPreview.vue'),
  'utf8',
)
const convertSource = fs.readFileSync(path.resolve(here, '../src/renderer/src/views/ConvertView.vue'), 'utf8')

test('fit is the 100 percent zoom baseline and content fit is removed', () => {
  assert.match(zoomPanSource, /scale\.value \/ \(fitScale\.value \|\| 1\)/)
  assert.match(zoomPanSource, /fitScale\.value = fitted\.scale/)
  assert.doesNotMatch(zoomPanSource, /fitMode|measureContent/)
  assert.doesNotMatch(publicationSource, /fitContent|fitToView\('content'\)/)
})

test('content fit centers the padded content in SVG coordinates', () => {
  const result = calculateZoomFit({ x: 100, y: 200, width: 600, height: 200 }, 400, 400, 20)
  assert.deepEqual(result, { scale: 0.625, tx: -50, ty: 12.5 })
})

test('fit never enlarges small content beyond 100 percent', () => {
  const result = calculateZoomFit({ x: 10, y: 20, width: 100, height: 50 }, 800, 600, 24)
  assert.equal(result.scale, 1)
  assert.equal(result.tx, 340)
  assert.equal(result.ty, 255)
})

test('page fit uses the full page and rejects empty measurements', () => {
  assert.deepEqual(
    calculateZoomFit({ x: 0, y: 0, width: 1240, height: 1754 }, 620, 877),
    { scale: 0.5, tx: 0, ty: 0 },
  )
  assert.equal(calculateZoomFit({ x: 0, y: 0, width: 0, height: 10 }, 100, 100), null)
})

test('page fit uses displayed dimensions for high-resolution PDF bitmaps', () => {
  assert.match(zoomPanSource, /contentW = img\.clientWidth \|\| img\.naturalWidth/)
  assert.match(zoomPanSource, /contentH = img\.clientHeight \|\| img\.naturalHeight/)

  // The PDF bitmap may be 850 px wide while its OMR-aligned element is 1700 px.
  // Fitting an 800 px viewport must use 1700 px and produce scale 0.5, not 1.
  const result = calculateZoomFit({ x: 0, y: 0, width: 1700, height: 1000 }, 800, 800)
  assert.equal(result.scale, 800 / 1700)
})

function makePreview(kind) {
  const events = new Map()
  let notifyResize
  const image = { clientWidth: 1200, clientHeight: 1600, naturalWidth: 1200, naturalHeight: 1600 }
  const svg = {
    width: { baseVal: { value: 1200 } },
    height: { baseVal: { value: 1600 } },
    viewBox: { baseVal: { width: 1200, height: 1600 } },
  }
  const inner = { style: {} }
  const viewport = {
    clientWidth: 800,
    clientHeight: 800,
    querySelector: (selector) => {
      if (selector === '.zp-inner img') return kind === 'image' ? image : null
      if (selector === '.zp-inner svg') return kind === 'svg' ? svg : null
      return selector === '.zp-inner' ? inner : null
    },
    addEventListener: (type, listener) => events.set(type, listener),
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
  }
  const exports = {}
  const load = (name) => name === '../utils/zoomFit' ? { calculateZoomFit } : require(name)
  new Function('exports', 'require', 'window', 'ResizeObserver', compiledZoomPan)(
    exports, load, { addEventListener() {} }, class {
      constructor(callback) { notifyResize = callback }
      observe() {}
    },
  )
  const preview = exports.useZoomPan(ref(viewport), { recenterOnResize: true })
  preview.bind()
  notifyResize()
  return {
    preview,
    inner,
    wheel: (event) => events.get('wheel')({ preventDefault() {}, deltaX: 0, deltaY: 0, ...event }),
    resize: (width) => {
      viewport.clientWidth = width
      notifyResize()
    },
  }
}

for (const kind of ['image', 'svg']) {
  test(`${kind} preview at fit zoom recenters on sidebar resize after a wheel pan`, () => {
    const { preview, inner, wheel, resize } = makePreview(kind)
    wheel({ deltaX: 12 })
    assert.equal(preview.displayPercent.value, '100%')
    resize(680)
    assert.equal(preview.tx.value, 40)
    assert.equal(preview.ty.value, 0)
    assert.equal(inner.style.transform, 'translate(40px, 0px) scale(0.5)')
    resize(500)
    assert.equal(preview.scale.value, 500 / 1200)
    assert.equal(preview.tx.value, 0)
    resize(800)
    assert.equal(preview.tx.value, 100)
  })

  test(`resizing the ${kind} preview preserves the viewed position at manual zoom`, () => {
    const { preview, wheel, resize } = makePreview(kind)
    wheel({ ctrlKey: true, deltaY: -1, clientX: 500, clientY: 400 })
    const scale = preview.scale.value
    const originalCenter = (400 - preview.tx.value) / scale
    resize(680)
    assert.equal(preview.scale.value, scale)
    assert.equal((340 - preview.tx.value) / scale, originalCenter)
  })
}

test('workspace publication preview opts into recentering on resize', () => {
  assert.match(convertSource, /<publication-preview\b[^>]*\brecenter-on-resize\b/)
  assert.match(publicationSource, /useZoomPan\(containerRef, \{ recenterOnResize: props\.recenterOnResize \}\)/)
})
