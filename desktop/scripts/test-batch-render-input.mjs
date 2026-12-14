import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const utils = load('utils/jianpuPageSections.ts')
const batchRender = load('utils/batchRender.ts')
const ocrText = load('utils/ocrText.ts')

test('batch render requests preserve page-local source metadata', () => {
  const pages = [
    {
      inputFileName: 'p1.png',
      inputFileId: 'input-1',
      originalFileId: 'original-1',
      musicxmlFileId: 'xml-1',
      jianpuText: '1 2 |',
      ocrText: '文字一',
    },
    {
      inputFileName: 'p2.png',
      inputFileId: 'input-2',
      originalFileId: '',
      musicxmlFileId: 'xml-2',
      jianpuText: '3 4 |',
      ocrText: '',
    },
  ]
  const text = utils.composeJianpuPageText(pages)
  const requests = batchRender.buildBatchRenderRequests(pages, {
    jianpuText: text,
    title: '简谱',
  })

  assert.equal(requests.length, 2)
  assert.equal(requests[0].page_image_file_id, 'original-1')
  assert.equal(requests[0].ocr_text, '文字一')
  assert.equal(requests[1].page_image_file_id, 'input-2')
  assert.equal(requests[1].jianpu_text, '3 4 |')
})

test('batch render title fallback preserves OCR titles and native MusicXML metadata', () => {
  const page = {
    inputFileName: 'scan.png', inputFileId: 'input', originalFileId: '',
    musicxmlFileId: 'xml', jianpuText: '1 2 |', ocrText: '',
    textAttachments: [{ id: 'title', role: 'title', text: ' 海阔天空 ', anchor: { kind: 'score_start' } }],
  }
  for (const options of [{}, { jianpuText: '1 2 |' }, { jianpuText: '1 2 |', combineJianpuText: true }]) {
    const [request] = batchRender.buildBatchRenderRequests([page], { ...options, fallbackTitle: '简谱' })
    assert.equal(request.title, '海阔天空')
  }
  const [explicit] = batchRender.buildBatchRenderRequests([page], { title: '自定曲名', fallbackTitle: '简谱' })
  assert.equal(explicit.title, '自定曲名')
  const untitled = { ...page, textAttachments: [] }
  assert.equal(batchRender.buildBatchRenderRequests([untitled], { fallbackTitle: '简谱' })[0].title, '简谱')
  const titledText = {
    ...untitled,
    jianpuText: '// @part 1 name="Piano"\ntitle=we are the world\n1=E\n4/4\n1 2 3 4 |',
  }
  assert.equal(batchRender.buildBatchRenderRequests([titledText], { fallbackTitle: '简谱' })[0].title, 'we are the world')
  const xmlOnly = { ...untitled, jianpuText: '' }
  assert.equal('title' in batchRender.buildBatchRenderRequests([xmlOnly], { fallbackTitle: '简谱' })[0], false)
})

test('sparse batch render requests preserve original source page index and anchors', () => {
  const pages = Array.from({ length: 6 }, (_, index) => ({
    inputFileName: `p${index + 1}.png`,
    inputFileId: `input-${index + 1}`,
    originalFileId: `original-${index + 1}`,
    musicxmlFileId: index === 3 ? 'xml-4' : '',
    jianpuText: index === 3 ? '1 2 |' : '',
    ocrText: '',
    textAnchors: index === 3 ? [{ source_id: 's1:i10' }] : [],
  }))
  const text = utils.composeJianpuPageText(pages)
  const requests = batchRender.buildBatchRenderRequests(pages, {
    jianpuText: text,
    title: '简谱',
  })

  assert.equal(requests.length, 1)
  assert.equal(requests[0].source_page_index, 3)
  assert.deepEqual(requests[0].text_anchors, [{ source_id: 's1:i10' }])
})

test('combined batch render keeps source pages separate', () => {
  const pages = [
    {
      inputFileName: 'p1.png',
      inputFileId: 'input-1',
      originalFileId: '',
      musicxmlFileId: 'xml-1',
      jianpuText: '1 |',
      ocrText: '',
    },
  ]

  assert.deepEqual(
    batchRender.buildBatchRenderRequests(pages, {
      jianpuText: '1 |\n2 |',
      title: '简谱',
      combineJianpuText: true,
    }),
    [{
      jianpu_text: '1 |\n2 |',
      include_ocr_text: false,
      title: '简谱',
    }],
  )
  assert.equal(batchRender.buildSourcePageRenderRequests(pages, '简谱').length, 1)
})

test('render response helpers use the complete page list and OCR text', () => {
  const pages = [
    { svg_file_id: 'svg-1', page_index: 0, page_width: 1, page_height: 1 },
  ]

  assert.deepEqual(batchRender.renderResponsePageIds(pages), ['svg-1'])
  assert.deepEqual(batchRender.renderResponsePageIds([]), [])
  assert.deepEqual(
    batchRender.renderResponsePageOcrTexts(pages),
    [{ page_index: 0, ocr_text: '' }],
  )
})

test('OCR text roundtrip preserves semantic attachment metadata', () => {
  const payload = JSON.stringify([{
    id: 'p0|ocr-1',
    text: '提示',
    bbox: [100, 200, 180, 228],
    role: 'expression',
    fontSize: 20,
    sourcePageIndex: 0,
    sourceAttachmentId: 'ocr-1',
    anchor: {
      kind: 'source_element',
      source_id: 's1:i9',
      offset_x: 12,
      offset_y: -4,
    },
  }])

  const blocks = ocrText.parseOcrText(payload)
  const roundtrip = ocrText.parseOcrText(ocrText.serializeOcrText(blocks))

  assert.equal(roundtrip[0].sourcePageIndex, 0)
  assert.equal(roundtrip[0].sourceAttachmentId, 'ocr-1')
  assert.equal(roundtrip[0].anchor.source_id, 's1:i9')
  assert.equal(roundtrip[0].anchor.offset_x, 12)
})

test('desktop batch payload matches the cross-page HTTP render regression', async () => {
  const { readFile } = await import('node:fs/promises')
  const fixture = new URL('../../tests/fixtures/desktop_cross_page.json', import.meta.url)
  const { source, pages } = JSON.parse(await readFile(fixture, 'utf8'))
  const inputs = pages.map(({ input_file_name: inputFileName }) => ({ inputFileName }))
  assert.deepEqual(batchRender.buildBatchRenderRequests(inputs, { jianpuText: source }), pages)
})

test('a blank source page must not reinsert previously recognized music', () => {
  const pages = [{ musicxmlFileId: 'old-xml' }, { inputFileName: 'p2.png' }]
  const jianpuText = '// @page 1\n// @page 2\n// @part 1 name="A"\nw0 |'
  const result = batchRender.buildBatchRenderRequests(pages, { jianpuText })
  assert.deepEqual(result.map(page => page.source_page_index), [1])
})
