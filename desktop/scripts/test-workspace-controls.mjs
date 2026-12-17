import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import { componentSources } from './lib/component-sources.mjs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const here = path.dirname(fileURLToPath(import.meta.url))
const jianpuTextState = load('utils/jianpuTextState.ts')
const editorViewport = load('utils/editorViewport.ts')
const historyPageState = load('utils/historyPageState.ts')

const recognizeViewSource = componentSources(path.resolve(here, '../src/renderer/src/views/RecognizeView.vue')).source
const convertViewSource = componentSources(path.resolve(here, '../src/renderer/src/views/ConvertView.vue')).source
const jianpuEditorSource = componentSources(path.resolve(here, '../src/renderer/src/components/JianpuEditor.vue')).source
const historySavePayloadSource = fs.readFileSync(
  path.resolve(here, '../src/renderer/src/utils/historySavePayload.ts'),
  'utf8',
)
const correctApiSource = fs.readFileSync(
  path.resolve(here, '../src/renderer/src/api/correct.ts'),
  'utf8',
)
const originalPreviewSource = componentSources(path.resolve(here, '../src/renderer/src/components/OriginalPreview.vue')).source
const svgPreviewSource = componentSources(path.resolve(here, '../src/renderer/src/components/PublicationPreview.vue')).source
const assistantStoreSource = fs.readFileSync(
  path.resolve(here, '../src/renderer/src/stores/assistant.ts'),
  'utf8',
)

test('assistant session deletion reports failures before mutating local state', () => {
  const match = assistantStoreSource.match(
    /async function deleteSession[\s\S]*?\n  }\n\n  async function send/,
  )
  assert.ok(match, 'deleteSession implementation should be present')

  const handler = match[0]
  assert.match(handler, /loading\.value\s*=\s*true/)
  assert.match(handler, /error\.value\s*=\s*''/)
  assert.match(
    handler,
    /try\s*\{[\s\S]*await requireData\(aiApi\.deleteChatSession\(sessionId\)\)/,
  )
  assert.match(
    handler,
    /catch \(e: unknown\)[\s\S]*error\.value\s*=\s*e instanceof Error/,
  )
  assert.match(handler, /finally\s*\{[\s\S]*loading\.value\s*=\s*false/)
  assert.ok(
    handler.indexOf('await requireData(aiApi.deleteChatSession(sessionId))')
      < handler.indexOf('sessions.value = sessions.value.filter'),
    'local session state must only change after the backend confirms deletion',
  )
})

test('resetting Jianpu replaces the source provenance snapshot', () => {
  const resetStart = convertViewSource.indexOf('async function resetAll')
  const resetEnd = convertViewSource.indexOf('async function toggleEditMode', resetStart)
  const resetHandler = convertViewSource.slice(resetStart, resetEnd)

  assert.match(resetHandler, /textAnchors:\s*textAnchorBaselineAnchors\.map/)
  assert.match(resetHandler, /textAnchorBaselineText:\s*resetJianpuText/)
  assert.match(resetHandler, /textHash:\s*await hashJianpuText\(resetJianpuText\)/)
  assert.match(resetHandler, /jianpuDirty:\s*false/)
  assert.match(resetHandler, /deletedSourceIds:\s*\[\]/)
})

test('marker correction uses the registered backend route and persists source state', () => {
  assert.match(correctApiSource, /const BASE = '\/correct'/)
  assert.doesNotMatch(correctApiSource, /\/api\/correct/)
  assert.match(convertViewSource, /workspacePersistence\.saveBatch/)
  assert.match(historySavePayloadSource, /omr_file_id:\s*page\.omrFileId/)
  assert.match(historySavePayloadSource, /deleted_source_ids:\s*page\.deletedSourceIds/)
  assert.doesNotMatch(historySavePayloadSource, /source_map_file_id:\s*[^,]+\|\|\s*undefined/)
})

test('marker correction preserves dirty Jianpu text instead of replacing it', () => {
  assert.match(convertViewSource, /hasJianpuTextEdits\(/)
  assert.match(convertViewSource, /preserveEditedJianpuText/)
  assert.match(convertViewSource, /reconcileTextAnchors\([\s\S]*data\.text_anchors/)
  assert.match(convertViewSource, /textAnchorBaselineText:/)
  assert.match(convertViewSource, /textAnchorBaselineAnchors[:,]/)
})

test('Jianpu edit detection survives history restore through the canonical text hash', async () => {
  const canonical = '1=C\n4/4\n1 2 3 4 |'
  const edited = '1=C\n4/4\n1 2 3 4 |\n// 用户编辑'
  const canonicalHash = await jianpuTextState.hashJianpuText(canonical)

  assert.equal(
    await jianpuTextState.hasJianpuTextEdits(canonical, canonical, canonicalHash),
    false,
  )
  assert.equal(
    await jianpuTextState.hasJianpuTextEdits(edited, canonical, canonicalHash),
    true,
  )
  assert.equal(
    await jianpuTextState.hasJianpuTextEdits(edited, edited, canonicalHash),
    true,
  )
  assert.equal(
    jianpuTextState.preserveEditedJianpuText(edited, '1=C\n4/4\n1 2 3 |', true),
    edited,
  )
  assert.equal(
    jianpuTextState.preserveEditedJianpuText(canonical, '1=C\n4/4\n1 2 3 |', false),
    '1=C\n4/4\n1 2 3 |',
  )
})

test('marker correction merges deleted notes into dirty Jianpu text', () => {
  const canonical = '1=C\n4/4\n1 2 3 4 5 |'
  const edited = '1=C\n4/4\n1 2 3 4 6 | // 用户备注'
  const corrected = '1=C\n4/4\n1 3 5 |'

  assert.equal(
    jianpuTextState.preserveEditedJianpuText(
      edited,
      corrected,
      true,
      canonical,
    ),
    '1=C\n4/4\n1 3 6 | // 用户备注',
  )
})

test('large generated corrections preserve user edits outside the diff fallback range', () => {
  const middle = 'a'.repeat(2100)
  const correctedMiddle = 'b'.repeat(2100)
  const baseline = `HEAD|${middle}|TAIL`
  const edited = `USER|${middle}|TAIL`
  const generated = `HEAD|${correctedMiddle}|TAIL`

  assert.equal(
    jianpuTextState.preserveEditedJianpuText(edited, generated, true, baseline),
    `USER|${correctedMiddle}|TAIL`,
  )
})

test('marker correction keeps canonical page text as the merge base', () => {
  const correctionStart = convertViewSource.indexOf('async function applyCorrections')
  const correctionEnd = convertViewSource.indexOf('function transposeOctaveShift', correctionStart)
  const correctionHandler = convertViewSource.slice(correctionStart, correctionEnd)

  assert.match(correctionHandler, /preserveEditedJianpuText\([\s\S]*page\.textAnchorBaselineText/)
  assert.match(correctionHandler, /jianpuText:\s*nextPageText/)
  assert.match(correctionHandler, /replaceJianpuSectionBody\([\s\S]*nextPageText/)
})

test('source selection scrolls a target note into the horizontal viewport', () => {
  assert.equal(
    editorViewport.horizontalScrollIntoView({
      scrollLeft: 0,
      clientWidth: 120,
      paddingLeft: 10,
      charWidth: 8,
      startColumn: 24,
      endColumn: 25,
    }),
    106,
  )
  assert.equal(
    editorViewport.horizontalScrollIntoView({
      scrollLeft: 160,
      clientWidth: 120,
      paddingLeft: 10,
      charWidth: 8,
      startColumn: 4,
      endColumn: 5,
    }),
    26,
  )
  assert.match(jianpuEditorSource, /nextTick\(\(\) => scrollRangeIntoView\(element, start, end\)\)/)
  assert.match(jianpuEditorSource, /horizontalScrollIntoView\(/)
})

test('original preview hit targets stay scoped to the displayed source-map sheet', () => {
  assert.match(
    originalPreviewSource,
    /sourceSheet\.value\?\.elements\.filter\(/,
  )
  assert.doesNotMatch(originalPreviewSource, /sheets\.flatMap\(/)
})

test('editable SVG preview renders no embedded static OCR', () => {
  assert.doesNotMatch(svgPreviewSource, /hide-static-ocr/)
  assert.doesNotMatch(svgPreviewSource, /shouldHideStaticOcr/)
  assert.doesNotMatch(
    svgPreviewSource,
    /props\.editableOcr\s*&&\s*ocrBlocks\.value\.length/,
  )
})

test('recognition dashboard keeps a stable first-row height across window states', () => {
  assert.match(
    recognizeViewSource,
    /grid-template-rows:\s*auto\s+minmax\(0,\s*1fr\)/,
  )
  assert.match(
    recognizeViewSource,
    /\.card-recognition\s*\{[^}]*min-height:\s*280px/s,
  )
  assert.match(
    recognizeViewSource,
    /@media \(max-height:\s*840px\)[\s\S]*?\.card-recognition\s*\{[^}]*min-height:\s*260px/s,
  )
  assert.doesNotMatch(recognizeViewSource, /minmax\((?:280|260)px,\s*auto\)/)
  assert.match(
    recognizeViewSource,
    /\.card-title\s*\{[^}]*flex-shrink:\s*0/s,
  )
  assert.match(recognizeViewSource, /\.card-recognition-log\s*\{[^}]*grid-row:\s*1 \/ span 2/s)
})

test('recognition controls stay inside the card while progress is visible', () => {
  assert.doesNotMatch(recognizeViewSource, /card-recognition--compact/)
  assert.match(
    recognizeViewSource,
    /'dashboard-grid--busy':\s*store\.activePageTaskCount/,
  )
  assert.match(
    recognizeViewSource,
    /\.dashboard-grid--busy\s*\{[^}]*grid-template-rows:\s*auto\s+minmax\(0,\s*1fr\)/s,
  )
  assert.match(
    recognizeViewSource,
    /@media \(max-height:\s*840px\)[\s\S]*?\.dashboard-grid--busy\s*\{[^}]*grid-template-rows:\s*auto\s+minmax\(0,\s*1fr\)/s,
  )
  assert.match(
    recognizeViewSource,
    /\.card-recognition \.card-footer\s*\{[^}]*flex-wrap:\s*nowrap/s,
  )
})

test('history preview support is defined in one place', () => {
  assert.equal(historyPageState.isPreviewableHistoryFile('score.PDF'), true)
  assert.equal(historyPageState.isPreviewableHistoryFile('score.musicxml'), false)
})

test('restored file checks only retain identity and file references', () => {
  const page = {
    id: 7, input_file_name: 'page.png', input_file_id: 'image', source_document_file_id: 'pdf',
    musicxml_file_id: 'xml', svg_file_id: 'svg', overlay_file_id: 'layer', source_map_file_id: 'map', omr_file_id: 'omr',
  }
  assert.deepEqual(historyPageState.restoredFileRefs({
    ...page, original_musicxml: '<score/>', working_musicxml: '<score/>', text_anchors: [{}], jianpu_text: '1 |',
  }), page)
})

test('engine menu only selects and both recognition buttons use the displayed engine', () => {
  const footer = recognizeViewSource.split('class="card-footer"')[1].split('</NDropdown>')[0]
  assert.match(footer, /v-model:value="store.autoReviewEnabled"/)
  assert.doesNotMatch(recognizeViewSource, /aiVisionEnabled|aiApi[.]transcribe/)
  assert.match(footer, /@click="recognize\(\)"[\s\S]*@click="recognizeAllPages"[\s\S]*class="ai-switch"[\s\S]*<NDropdown/)
  assert.match(footer, /@select="temporaryEngine = \$event"/)
  assert.match(footer, /names\[taskEngine\]/)
  assert.match(recognizeViewSource, /const engine = taskEngine.value[\s\S]*submitRecognitionTargets\(targets, 'omr', engine\)/)
  assert.match(recognizeViewSource, /submitPages\(recognizeTargetPages.value\)/)
  assert.match(recognizeViewSource, /submitPages\(startablePages.value\)/)
})
