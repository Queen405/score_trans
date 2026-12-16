import { createLoader } from './lib/load-source.mjs'
import { componentSources } from './lib/component-sources.mjs'
import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { compileTemplate, parse } from 'vue/compiler-sfc'

const here = path.dirname(fileURLToPath(import.meta.url))
const source = (relativePath) => relativePath.endsWith('.vue')
  ? componentSources(path.resolve(here, relativePath)).source
  : fs.readFileSync(path.resolve(here, relativePath), 'utf8')

const logStoreSource = source('../src/renderer/src/stores/log.ts')
const appSource = source('../src/renderer/src/App.vue')
const logPanelSource = source('../src/renderer/src/components/LogPanel.vue')
const uploaderSource = source('../src/renderer/src/components/FileUploader.vue')
const recognizeSource = source('../src/renderer/src/views/RecognizeView.vue')
const assistantComponentSource = source('../src/renderer/src/components/AiAssistant.vue')
const assistantStoreSource = source('../src/renderer/src/stores/assistant.ts')
const editorSource = source('../src/renderer/src/components/JianpuEditor.vue')
const convertSource = source('../src/renderer/src/views/ConvertView.vue')
const originalPaneSource = source('../src/renderer/src/components/WorkspaceOriginalPane.vue')
const originalPreviewSource = source('../src/renderer/src/components/OriginalPreview.vue')
const publicationPreviewSource = source('../src/renderer/src/components/PublicationPreview.vue')

const markerInspectorSource = source('../src/renderer/src/components/MarkerInspector.vue')
const shapeDescriptorSource = source('../src/renderer/src/utils/shapeDescriptor.ts')
const playerSource = source('../src/renderer/src/components/JianpuPlayer.vue')
const playerComposableSource = source('../src/renderer/src/composables/usePlayerPiano.ts')
const playerPreferencesPath = path.resolve(
  here,
  '../src/renderer/src/utils/playerPreferences.ts',
)
const playerLoadIdPath = path.resolve(
  here,
  '../src/renderer/src/utils/playerLoadId.ts',
)

async function importTranspiledTypeScript(filePath) {
  const sourceText = fs.readFileSync(filePath, 'utf8')
  const compiled = ts.transpileModule(sourceText, {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
    fileName: filePath,
  }).outputText
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)
}

function isInsideScriptSetup(vueSource, token) {
  const setupStart = vueSource.indexOf('<script setup')
  const setupEnd = vueSource.indexOf('</script>', setupStart)
  const tokenIndex = vueSource.indexOf(token)
  return setupStart >= 0 && tokenIndex > setupStart && tokenIndex < setupEnd
}

function countTemplateRoots(vueSource) {
  const { descriptor } = parse(vueSource, { filename: 'ConvertView.vue' })
  assert.ok(descriptor.template)
  const result = compileTemplate({
    source: descriptor.template.content,
    filename: 'ConvertView.vue',
    id: 'workspace-root-check',
  })
  assert.deepEqual(result.errors, [])
  return result.ast.children.filter((child) => child.type === 1).length
}

test('log state is bounded and LogPanel uses its stable entry ids', () => {
  assert.match(logStoreSource, /MAX_LOG_ENTRIES\s*=\s*1000/)
  assert.match(logStoreSource, /id:\s*nextLogId/)
  assert.match(logStoreSource, /\.splice\(0,\s*overflow\)/)
  assert.match(logPanelSource, /ref="logContainer"/)
  assert.match(logPanelSource, /:key="entry\.id"/)
  assert.doesNotMatch(logPanelSource, /:key="i"/)
})

test('PDF preview re-renders without changing the OMR coordinate system', () => {
  assert.match(originalPreviewSource, /:src="displayFileUrl"/)
  assert.match(originalPreviewSource, /fetchPdfPageBlob/)
  assert.match(originalPreviewSource, /PDF_PREVIEW_DEBOUNCE_MS = 180/)
  assert.match(originalPreviewSource, /pdfPreviewTargetWidth/)
  assert.match(originalPreviewSource, /逻辑尺寸始终保持 OMR 坐标系/)
  assert.match(originalPreviewSource, /clearPdfPreviewCache\(\)/)
})

test('marker candidate maps preserve the native overlay and use contour hit paths', () => {
  assert.match(originalPreviewSource, /parsed\.version === 3/)
  assert.match(originalPreviewSource, /dimmed: showOverlay && canShowOverlay/)
  assert.match(originalPreviewSource, /\.scan-img\.dimmed\s*\{[^}]*opacity:\s*0\.75;/)
  assert.doesNotMatch(originalPreviewSource, /\.scan-img\.dimmed\s*\{[^}]*filter:/)
  assert.match(originalPreviewSource, /\.preview-viewport\s*\{[^}]*contain:\s*paint;/)
  assert.doesNotMatch(originalPreviewSource, /\.zp-inner\s*\{[^}]*will-change:\s*transform/)
  assert.doesNotMatch(originalPreviewSource, /<rect[\s\S]*?entity-box/)
  assert.match(originalPreviewSource, /:d="element\.hit_path"/)
  assert.match(convertSource, /@select-source="handleOriginalSourceClick"/)
  // 删除/恢复由语义命中层单击驱动，面板只做候选选择
  assert.match(originalPaneSource, /@toggle-delete="toggleEntityDelete"/)
  assert.match(originalPreviewSource, /if \(entity\) \{[\s\S]*?emit\('toggleDelete', sourceId\)/)
})

test('partial candidate application stays pending instead of reporting false success', () => {
  assert.match(convertSource, /const unresolvedCandidateIds = Object\.keys/)
  assert.match(convertSource, /convert\.marker\.candidatesNotReady/)
  assert.match(convertSource, /const unappliedCandidateSelections = Object\.fromEntries/)
  assert.match(convertSource, /!\(sourceId in appliedCandidateSelections\)/)
  assert.match(convertSource, /recognitionCandidateSelections: savedCandidateSelections/)
  assert.match(convertSource, /\.\.\.unappliedCandidateSelections/)
  assert.match(convertSource, /message\.warning\(t\('convert\.marker\.applyPartial'/)
  assert.match(convertSource, /return false/)
})

test('applied deletions stay clickable in edit mode so they can be restored', () => {
  // 已应用的删除若从命中层剔除，用户就再也没法点回来，因此编辑态必须保留命中区
  assert.match(
    source('../src/renderer/src/composables/useSourceMarkers.ts'),
    /markerTargets\([\s\S]*?appliedDeletedSourceIdSet\.value[\s\S]*?if \(deletedIds\.has\(element\.source_id\)\) return props\.editable/,
  )
  // 已删除记号悬停提示「恢复」，而不是再次预览删除
  assert.match(
    originalPreviewSource,
    /'source-hit--deleted': editable && isElementDeleted\(element\.source_id\)/,
  )
  assert.match(originalPreviewSource, /t\('convert\.marker\.restore'\)/)
  // 再次点击后虚线转绿，表示等待应用即可恢复
  assert.match(originalPreviewSource, /deleted-mark--restore/)
})

test('uploader queue is instance scoped', () => {
  assert.ok(isInsideScriptSetup(uploaderSource, 'const uploadQueue'))
})

test('uploader reports individual upload failures while continuing the queue', () => {
  assert.match(uploaderSource, /const \{ upload, uploading, progress, phase, error \} = useFileUpload\(\)/)
  assert.match(uploaderSource, /const uploadErrors = ref<Notice\[\]>\(\[\]\)/)
  assert.match(uploaderSource, /v-if="uploadErrors\.length"/)
  assert.match(uploaderSource, /notice\('issue\.uploadFailed'/)
  assert.match(uploaderSource, /log\.addError\(message\)/)
  assert.doesNotMatch(uploaderSource, /if \(!result\)\s*throw/)
})

test('renderer uses the typed preload API without global any escapes', () => {
  const rendererRoot = path.resolve(here, '../src/renderer/src')
  const guardedFiles = [
    'components/settings/PathSettingControl.vue',
    'stores/settings.ts',
    'views/ConvertView.vue',
  ]
  for (const relativePath of guardedFiles) {
    const sourceText = fs.readFileSync(path.join(rendererRoot, relativePath), 'utf8')
    assert.doesNotMatch(sourceText, /\(globalThis as any\)\.api/)
    assert.doesNotMatch(sourceText, /\(window as any\)\.api/)
  }
})

test('assistant animation timers are replaced and cleared on unmount', () => {
  assert.match(assistantComponentSource, /let animationTimer:/)
  assert.match(assistantComponentSource, /function scheduleAnimationFinish/)
  assert.match(
    assistantComponentSource,
    /onUnmounted\(\(\) => \{[\s\S]*clearTimeout\(animationTimer\)/,
  )
})

test('assistant stays mounted across tab switches so streams survive navigation', () => {
  assert.match(
    appSource,
    /<ai-assistant\s+v-show="activeTab === 'convert'"\s+:workspace-active="activeTab === 'convert'"\s*\/>/,
  )
  assert.doesNotMatch(appSource, /<ai-assistant\s+v-if=/)
  // Unmount abort only fires when the whole app is destroyed, not on tab switch.
  assert.match(
    assistantComponentSource,
    /onUnmounted\(\(\) => \{[\s\S]*assistant\.abortStream\(\)/,
  )
})

test('workspace view has one element root so App v-show can hide it', () => {
  assert.equal(countTemplateRoots(convertSource), 1)
})

test('all close paths share the guarded request protocol', () => {
  assert.match(appSource, /onCloseRequested\(handleCloseRequested\)/)
  assert.match(appSource, /settings\.draftDirty[\s\S]*processCloseRequest/)
  assert.match(appSource, /store\.hasUnsavedChanges/)
  assert.match(appSource, /store\.hasPersistableUnsavedChanges/)
  assert.match(
    appSource,
    /saveAllUnsavedBatches\(store,\s*\{[\s\S]*mode:\s*'discard'[\s\S]*\}\)/,
  )
  assert.match(appSource, /store\.isBusy \|\| store\.backgroundTaskCount > 0/)
  assert.match(appSource, /resolveCloseRequest\(request\.requestId, 'cancel'\)/)
  assert.match(appSource, /resolveCloseRequest\(request\.requestId, 'proceed'\)/)
})

test('history deletion marks matching workspace batches as unpersistable', async () => {
  const deleted = []
  const forgotten = []
  const store = {
    markAllHistoryBatchesDeleted: () => deleted.push('all'),
    markHistoryBatchDeleted: id => deleted.push(id),
  }
  const load = createLoader({
    '../stores/reviewJobs': { useReviewJobs: () => ({ forget() {} }) },
    '../utils/pendingReview': { clearPendingReviews() {} },
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/recognition': { useRecognitionStore: () => ({ forgetBatch: id => forgotten.push(id) }) },
    '../stores/log': { useLogStore: () => ({ addError: assert.fail }) },
    '../api/history': { historyApi: { deleteAll: async () => {}, deleteOne: async () => {} } },
    '../api/client': { requireData: result => result },
    'naive-ui': { useMessage: () => ({ success() {} }) },
    '../i18n': { t: key => key },
  })
  const list = {
    histBatches: { value: [{ id: 1 }, { id: 2 }] }, historyTotal: { value: 2 },
    loadHistory() {}, clearHistoryList() { list.histBatches.value = [] },
  }
  const details = { expandedBatchId: { value: 2 }, clearDetails() { details.expandedBatchId.value = null } }
  const actions = load('composables/useHistoryDeletion.ts').useHistoryDeletion(list, details)
  await actions.handleDeleteBatch(1)
  assert.deepEqual(list.histBatches.value, [{ id: 2 }])
  assert.equal(details.expandedBatchId.value, 2)
  await actions.handleDeleteAll()
  assert.equal(details.expandedBatchId.value, null)
  assert.deepEqual(deleted, [1, 'all'])
  assert.deepEqual(forgotten, [1, undefined])
})

test('convert guards destructive actions and shows the current unsaved state', () => {
  assert.match(convertSource, /store\.currentBatchHasUnsavedChanges/)
  assert.match(convertSource, /t\('convert\.panel\.unsavedHint'\)/)
  assert.match(convertSource, /await confirmDiscardUnsaved\('reset'\)/)
  assert.match(convertSource, /await confirmDiscardUnsaved\('restore'\)/)
  assert.match(convertSource, /<DiscardConfirmation[^>]*@settle="settleDiscardConfirmation"/)
  assert.match(source("../src/renderer/src/components/DiscardConfirmation.vue"), /:mask-closable="false"/)
})

test('assistant store cleans pending temp messages on abort and error paths', () => {
  // A shared cleanup helper must exist and be invoked on the aborted early returns.
  assert.match(assistantStoreSource, /const dropPendingMessages = \(\): void => \{/)
  const abortReturns = assistantStoreSource.match(/if \(controller\.signal\.aborted\) \{[\s\S]*?\n\s*return\n\s*\}/g) ?? []
  assert.ok(
    abortReturns.length >= 2,
    `expected both aborted early-return paths to clean up, found ${abortReturns.length}`,
  )
  for (const block of abortReturns) {
    assert.match(block, /dropPendingMessages\(\)/)
  }
  assert.match(
    assistantStoreSource,
    /if \(savedStreamMessages\) \{[\s\S]*savedStreamMessages = savedStreamMessages\.filter/,
  )
})

test('assistant streaming replaces the message object', () => {
  assert.doesNotMatch(assistantStoreSource, /target\.content\s*\+=/)
  assert.match(
    assistantStoreSource,
    /messages\.value\[targetIndex\]\s*=\s*\{[\s\S]*content:/,
  )
})

test('editor does not rewrite externally restored model text', () => {
  assert.doesNotMatch(editorSource, /function needsFormat/)
  assert.doesNotMatch(editorSource, /function formatMeasures/)
  const modelWatcher = editorSource.match(/watch\(\(\) => props\.modelValue,[\s\S]*?\}, \{ immediate: true \}\)/)
  assert.ok(modelWatcher)
  assert.doesNotMatch(modelWatcher[0], /emit\('update:modelValue'/)
})

test('handwritten drafts keep page and part markers in editor and output requests', () => {
  assert.deepEqual(convertSource.replaceAll('\r\n', '\n').match(/store\.startManualJianpu\([^\n]+/g), [
    "store.startManualJianpu('', t('convert.editor.untitledManualJianpu'))",
  ])
  assert.match(convertSource, /:read-only="reviewLocked \|\| !store\.currentBatchId"/)
  assert.match(editorSource, /:readonly="readOnly \|\| transposing"/)
  assert.match(editorSource, /jianpuMeasureIndex\(props\.modelValue,/)
  assert.match(convertSource, /:jianpu-text="jianpuText"/)
  assert.match(convertSource, /syntaxStore\.resetForDocument\(store\.currentBatchJianpuText\)/)
  assert.match(convertSource, /watch\(jianpuText, \(v, previous\)[\s\S]*?syntaxStore\.schedule\(v\)/)
  assert.match(convertSource, /function buildCurrentBatchRenderRequest\([\s\S]*?text = jianpuText\.value,[\s\S]*?jianpuText: text/)
})

test('convert distinguishes one external editor sync without a nextTick timing flag', () => {
  assert.doesNotMatch(convertSource, /programmaticUpdate/)
  assert.match(convertSource, /let editorSyncGeneration = 0/)
  assert.match(convertSource, /pendingExternalEditorSync = \{ generation, text: v \}/)
  assert.match(convertSource, /const isExternalSync = pendingExternalEditorSync\?\.text === v/)
  assert.match(convertSource, /if \(isExternalSync\) \{\s*pendingExternalEditorSync = null/)
})

test('recognition aligns and captures an immutable text-anchor baseline', () => {
  assert.match(recognizeSource, /receiveResult\(target, historyPageId, submittedTaskId, mode\)/)
  assert.match(recognizeSource, /stagePipelineResult\(target, taskId, result\)/)
})

test('transcription aligns the first page to the inserted tempo and hashes the final body', async () => {
  const load = createLoader()
  const { transcribePage } = load('composables/recognition/transcriptionPage.ts')
  const { hashJianpuText } = load('utils/jianpuTextState.ts')
  const text = '1=C\n4/4\n5 6 7 1 |'
  const start = text.indexOf('5')
  const anchor = { source_id: 's1:i1', start_utf16: start, end_utf16: start + 1, role: 'note', valid: true }
  const doc = { jianpu_text: text, text_hash: 'source', text_anchors: [anchor] }
  const page = { status: 'transcription_pending', svgFileIds: [] }
  const result = await transcribePage(page, doc, undefined, true, false)
  assert.match(result.jianpuText, /tempo=/)
  assert.equal(result.textHash, await hashJianpuText(result.jianpuText))
  assert.equal(result.textAnchorBaselineText, result.jianpuText)
  assert.deepEqual(result.textAnchorBaselineAnchors, result.textAnchors)
  const [mapped] = result.textAnchors
  assert.equal(result.jianpuText.slice(mapped.start_utf16, mapped.end_utf16), '5')
  assert.equal(mapped.source_id, anchor.source_id)
  assert.equal(mapped.valid, true)
  assert.equal(anchor.start_utf16, start)
  const following = await transcribePage(page, doc, undefined, false, false)
  assert.equal(following.jianpuText, text)
  assert.equal(following.textHash, 'source')
})

test('editor reconciles only changed page bodies from their baselines', () => {
  assert.match(convertSource, /previousSection\.body === currentSection\.body/)
  assert.match(
    convertSource,
    /reconcileTextAnchors\(\s*page\.textAnchorBaselineText,\s*currentSection\.body,\s*page\.textAnchorBaselineAnchors,\s*page\.textAnchors/s,
  )
  assert.match(convertSource, /textAnchorBaselineText:\s*resetJianpuText/)
  assert.match(convertSource, /textAnchorBaselineAnchors[:,]/)
  assert.match(convertSource, /await hashJianpuText\(resetJianpuText\)/)
  assert.match(convertSource, /await hashJianpuText\(corrected\.jianpuText\)/)
  assert.match(convertSource, /try \{[\s\S]*parseJianpuPageSections\(previous\)[\s\S]*catch/)
  assert.match(convertSource, /catch[\s\S]*valid:\s*false/)
  const handlerStart = convertSource.indexOf('function updateTextAnchorsAfterEdit')
  const handlerEnd = convertSource.indexOf('async function handleOriginalSourceClick', handlerStart)
  const handler = convertSource.slice(handlerStart, handlerEnd)
  assert.ok(
    handler.indexOf('if (!previousSection || !currentSection)')
      < handler.indexOf('if (!page.textAnchorBaselineAnchors.length)'),
    'missing sections must invalidate current anchors before empty baselines skip diffing',
  )
})

test('rekey responses use semantic anchor mappings and refresh baselines', () => {
  assert.match(editorSource, /rekey-applied/)
  assert.match(editorSource, /anchor_mapping/)
  assert.match(convertSource, /updateTextAnchorsAfterRekey/)
  assert.match(convertSource, /textAnchorBaselineText:\s*afterSection\.body/)
  assert.match(convertSource, /textAnchorBaselineAnchors:\s*localAnchors/)
})

test('rekey metadata is announced before the model update', () => {
  const rekeyEvent = editorSource.indexOf("emit('rekey-applied'")
  const modelUpdate = editorSource.indexOf('applyTransposed(pending.text, transposed)')
  assert.ok(rekeyEvent >= 0)
  assert.ok(modelUpdate >= 0)
  assert.ok(rekeyEvent < modelUpdate, 'rekey marker must be queued before v-model changes')
})

test('stale rekey metadata falls back to ordinary anchor reconciliation', () => {
  const watcherStart = convertSource.indexOf('watch(jianpuText')
  const watcherEnd = convertSource.indexOf("}, { immediate: true })", watcherStart)
  const watcher = convertSource.slice(watcherStart, watcherEnd)
  assert.match(watcher, /rekey\.before === previous/)
  assert.match(watcher, /rekey\.after === v/)
  assert.match(watcher, /else if \(isUserEdit\) \{[\s\S]*updateTextAnchorsAfterEdit\(/)
})

test('original preview separates valid, invalidated, and never-mapped sources', () => {
  assert.match(convertSource, /:mapped-source-ids="mappedSourceIds"/)
  assert.match(convertSource, /anchor\.valid !== false/)
  assert.match(convertSource, /textAnchorBaselineAnchors[\s\S]*\.map\(\(anchor\) => anchor\.source_id\)/)
  assert.match(originalPreviewSource, /mappedSourceIds\?: string\[\]/)
  assert.match(originalPreviewSource, /const mappedSourceIdSet = computed/)
  assert.match(originalPreviewSource, /!mappedSourceIdSet\.value\.has\(element\.source_id\)/)
  assert.doesNotMatch(originalPreviewSource, /if \(!mappedSourceIdSet\.value\.size/)
})

test('text editor exposes page-scoped anchors for every page in the batch', () => {
  assert.match(convertSource, /pageScopedEditorAnchors/)
  assert.match(convertSource, /anchors: page\.textAnchors/)
  assert.match(convertSource, /bodyOffset: jianpuPageSectionBodyOffset/)
  assert.match(editorSource, /@click="handleEditorClick"/)
  assert.match(convertSource, /@locate-source="handleLocateSourceFromRender"/)
})

test('rendered Jianpu supports Ctrl-click source navigation with note-specific ids', () => {
  assert.match(publicationPreviewSource, /@click="handleScoreClick"/)
  assert.match(publicationPreviewSource, /data-source-role-note/)
  assert.match(publicationPreviewSource, /noteSourceId\(target\)/)
  assert.match(publicationPreviewSource, /nearestSourceHitCandidate/)
  assert.match(publicationPreviewSource, /\.source-anchor \[data-source-role="note"\]/)
  assert.match(publicationPreviewSource, /emit\('locate-source'/)
  assert.doesNotMatch(publicationPreviewSource, /flashBoxes\(\[hit\.box\]\)/)
  assert.match(publicationPreviewSource, /text\[opacity="0"\]/)
  assert.ok(publicationPreviewSource.includes('[data-source-role][data-source-ids]'))
  assert.match(publicationPreviewSource, /ids\.includes\(sourceId\)/)
  assert.match(publicationPreviewSource, /for \(const box of boxes\)/)
  assert.doesNotMatch(publicationPreviewSource, /: anchors\s*\n\s*if \(!resolvedTargets/)
  assert.match(publicationPreviewSource, /pointer-events:\s*none/)
  assert.match(publicationPreviewSource, /transformSourceHitBox/)
  assert.match(publicationPreviewSource, /target\.querySelectorAll<SVGGraphicsElement>\('path'\)/)
  assert.match(convertSource, /@locate-source="handleLocateSourceFromRender"/)
  assert.match(convertSource, /sourceId\.match\(\/\^p\(\d\+\)\\|/)
  assert.match(convertSource, /store\.selectPageById\(sourcePage\.id\)/)
})

test('original-score navigation loads compact cross-page lookup on demand', () => {
  assert.match(convertSource, /renderApi\.pageNavigation\(ids\.slice/)
  assert.match(convertSource, /if \(renderSourcePageLookup\.value\[scopedSourceId\] === undefined\) await ensureRenderNavigation\(\)/)
  assert.doesNotMatch(convertSource, /sourcePageIndexLookup\(svg, index\)/)
  assert.match(convertSource, /renderSourcePageLookup\.value = lookup/)
  assert.match(convertSource, /finalRenderPageIndex\.value = targetPage/)
})

test('original source navigation matches rendered Jianpu flash and centers a local zoom', () => {
  assert.match(originalPreviewSource, /SOURCE_FOCUS_ZOOM = 1\.8/)
  assert.match(originalPreviewSource, /SOURCE_FOCUS_DURATION_MS = 1500/)
  assert.match(originalPreviewSource, /zp\.fitScale\.value \* SOURCE_FOCUS_ZOOM/)
  assert.match(originalPreviewSource, /scaleRatio \* \(targetCenterX - zp\.tx\.value\)/)
  assert.match(originalPreviewSource, /scaleRatio \* \(targetCenterY - zp\.ty\.value\)/)
  assert.match(originalPreviewSource, /source-flash-overlay/)
  assert.match(originalPreviewSource, /offset: 0\.1/)
  assert.match(originalPreviewSource, /offset: 0\.4/)
  assert.match(originalPreviewSource, /offset: 0\.55/)
  assert.match(originalPreviewSource, /offset: 0\.85/)
  assert.match(originalPreviewSource, /duration: SOURCE_FOCUS_DURATION_MS, easing: 'ease-out'/)
  assert.match(originalPreviewSource, /fill: rgba\(217, 119, 6, 0\.22\)/)
  assert.match(originalPreviewSource, /stroke: #d97706/)
  assert.match(originalPreviewSource, /stroke-width: 2/)
  assert.doesNotMatch(originalPreviewSource, /source-focus-halo|fill-opacity: 0\.32/)
})

test('Jianpu-to-original navigation suppresses reverse Jianpu location', () => {
  assert.match(convertSource, /if \(jianpuToOriginalNavigationDepth > 0\) return/)
  const start = convertSource.indexOf('async function handleLocateSourceFromText')
  const end = convertSource.indexOf('async function handleLocateSourceFromRender', start)
  const handler = convertSource.slice(start, end)
  assert.match(handler, /jianpuToOriginalNavigationDepth \+= 1/)
  assert.match(handler, /finally \{/)
  assert.match(handler, /await nextTick\(\)/)
  assert.match(handler, /jianpuToOriginalNavigationDepth -= 1/)
})

test('source-link page changes preserve the editor viewport while ordinary page changes still flash', () => {
  assert.match(
    convertSource,
    /preserveEditorForSourcePageId = sourcePage\.id\s+try \{\s+store\.selectPageById\(sourcePage\.id\)\s+await nextTick\(\)/,
  )
  assert.match(
    convertSource,
    /if \(!isViewingFinal\.value && store\.currentPage\?\.id !== preserveEditorForSourcePageId\) \{\s+flashCurrentPageSection\(/,
  )
})

test('Jianpu source links use Ctrl-click and only underline the hovered mapped note', () => {
  assert.match(editorSource, /@click="handleEditorClick"/)
  assert.match(editorSource, /@mousemove="handleEditorMouseMove"/)
  assert.match(editorSource, /@mouseleave="clearCtrlHover"/)
  assert.doesNotMatch(editorSource, /@contextmenu="handleContextMenu"/)
  assert.match(editorSource, /source-note-link-hover/)
  assert.match(editorSource, /text-decoration: underline/)
  assert.doesNotMatch(editorSource, /class="editor-source-note-marker"/)
  assert.match(editorSource, /event\.ctrlKey \|\| event\.metaKey/)
})

test('snapshot restore reconciles page anchors from their canonical baselines', () => {
  const start = convertSource.indexOf('async function restoreJianpuSnapshot')
  const end = convertSource.indexOf('function confirmDiscardUnsaved', start)
  const handler = convertSource.slice(start, end)

  assert.match(handler, /reconcileTextAnchors\(/)
  assert.match(handler, /page\.textAnchorBaselineText/)
  assert.match(handler, /page\.textAnchorBaselineAnchors/)
  assert.match(handler, /textAnchors:\s*update\.anchors/)
  assert.match(handler, /if \(!section\)[\s\S]*valid:\s*false/)
})

test('history restore treats persisted empty baseline anchors as authoritative', () => {
  const { historyPageContent } = createLoader()('utils/historyPageState.ts')
  const anchors = [{ source_id: 's1:g2' }]
  const page = { jianpu_text: '1 |', text_anchors: anchors }
  const empty = historyPageContent({ ...page, text_anchor_baseline_text: '', text_anchor_baseline_anchors: [] })
  assert.deepEqual(empty.textAnchorBaselineAnchors, [])
  assert.equal(empty.textAnchorBaselineText, '')
  const unset = historyPageContent(page, '2 |')
  assert.deepEqual(unset.textAnchorBaselineAnchors, anchors)
  assert.equal(unset.textAnchorBaselineText, '2 |')
})

test('player uses only the shared local piano sampler and releases its resources', () => {
  assert.match(playerComposableSource, /new Tone\.Sampler\(/)
  assert.match(playerComposableSource, /PIANO_SAMPLER_URLS/)
  assert.match(playerComposableSource, /pianoLoadPromise/)
  assert.match(playerComposableSource, /piano\.value\?\.releaseAll\(\)/)
  assert.match(playerComposableSource, /piano\.value\.dispose\(\)/)
  assert.doesNotMatch(playerComposableSource, /Tone\.(?:PolySynth|Synth)/)
  assert.match(playerSource, /player\.isLoading\.value/)
  assert.match(playerSource, /loadingAudio/)
})

test('player volume parsing clamps persistence to the supported range', async () => {
  assert.ok(fs.existsSync(playerPreferencesPath))
  const preferences = await importTranspiledTypeScript(playerPreferencesPath)

  assert.equal(preferences.parsePlayerVolume(null), 0.8)
  assert.equal(preferences.parsePlayerVolume('0'), 0)
  assert.equal(preferences.parsePlayerVolume('0.42'), 0.42)
  assert.equal(preferences.parsePlayerVolume('1'), 1)
  assert.equal(preferences.parsePlayerVolume('-0.1'), 0.8)
  assert.equal(preferences.parsePlayerVolume('1.1'), 0.8)
  assert.equal(preferences.parsePlayerVolume('broken'), 0.8)
  assert.match(playerSource, /loadPlayerVolume/)
  assert.match(playerSource, /savePlayerVolume/)
})

test('player load keys include the full Jianpu text instead of a shared prefix', async () => {
  assert.ok(fs.existsSync(playerLoadIdPath))
  const { buildPlayerLoadId } = await importTranspiledTypeScript(playerLoadIdPath)
  const commonPrefix = '1 2 3 4 5 6 7 | '.repeat(5)
  const firstText = `${commonPrefix}1 - 1`
  const changedText = `${commonPrefix}7 - 7`

  assert.notEqual(firstText.slice(0, 50), '')
  assert.equal(firstText.slice(0, 50), changedText.slice(0, 50))
  assert.notEqual(
    buildPlayerLoadId({ jianpuText: firstText }),
    buildPlayerLoadId({ jianpuText: changedText }),
  )
  assert.equal(
    buildPlayerLoadId({ jianpuText: firstText }),
    buildPlayerLoadId({ jianpuText: firstText }),
  )
})

test('player exposes fixed playback rates and resets them only for a new batch', () => {
  assert.match(playerSource, /PLAYBACK_RATES/)
  assert.match(playerSource, /player\.rate\.value/)
  assert.match(playerSource, /player\.setRate/)
  assert.doesNotMatch(playerSource, /n-input-number/)
  assert.doesNotMatch(playerSource, /resetBpm/)
  assert.match(convertSource, /:session-key="store\.currentBatchId"/)
})

test('player load identity ignores backing XML changes when the batch has Jianpu text', async () => {
  const { buildPlayerLoadId } = await importTranspiledTypeScript(playerLoadIdPath)
  const jianpuText = '1 2 3 4 |'
  assert.equal(
    buildPlayerLoadId({ jianpuText, musicxmlFileIds: ['old-a', 'b'] }),
    buildPlayerLoadId({ jianpuText, musicxmlFileIds: ['new-a', 'b'] }),
  )
  assert.notEqual(
    buildPlayerLoadId({ musicxmlFileIds: ['a', 'b'] }),
    buildPlayerLoadId({ musicxmlFileIds: ['a', 'new-b'] }),
  )
})

test('MIDI generation failures unload stale audio and notify the user', () => {
  assert.match(playerSource, /useMessage\(\)/)
  assert.match(playerSource, /useLogStore\(\)/)
  assert.match(playerSource, /player\.unload\(\)/)
  assert.match(playerSource, /message\.error\(/)
})

test('syntax validation blocks output with a user-visible log and toast', () => {
  assert.match(
    playerSource,
    /if \(error instanceof ApiError && error\.code === 'jianpu_syntax'\) \{[\s\S]*logStore\.addError[\s\S]*message\.error/s,
  )
  assert.match(convertSource, /function handleJianpuOutputBlocked/)
  assert.match(convertSource, /syntaxBlockMsg/)
  assert.doesNotMatch(convertSource, /normalizeJianpuText\(\{ jianpu_text: savedJianpu/)
  assert.match(convertSource, /markBatchRenderPageOcrClean\(\)/)
})

test('delete-markers mode toggles label, cancels pending load, and gates apply on baseline diff', () => {
  // 入口/取消 二态标签
  assert.match(originalPaneSource, /\{\{ editMode \? t\('common\.action\.cancel'\) : t\('convert\.marker\.deleteMark'\) \}\}/)
  // 应用按钮文案与加载态守卫
  assert.match(convertSource, /const loadingEntities = ref\(false\)/)
  assert.match(originalPaneSource, /:disabled="loadingEntities \|\| !canEditMarkers"/)
  assert.match(
    originalPaneSource,
    /@click="applyCorrections\(\)"[\s\S]*?>\s*\{\{ t\('convert\.marker\.apply'\) \}\}\s*<\/n-button>/,
  )
  // 拆分进入/取消；取消时终止未完成加载并恢复已应用基线
  assert.match(convertSource, /async function enterEditMode\(\)/)
  assert.match(convertSource, /function cancelEditMode\(\)/)
  assert.match(convertSource, /entityLoadController\?\.abort\(\)/)
  assert.match(
    convertSource,
    /new Set\(store\.currentPage\?\.deletedSourceIds \?\? \[\]\)/,
  )
  // apply 守卫基于"相对已应用基线的差异"，而非"删除数为 0"
  assert.match(convertSource, /const hasPendingChange =/)
  assert.doesNotMatch(convertSource, /未删除任何标记/)
  // 只有点「应用」才会提交并退出编辑模式
  assert.match(
    convertSource,
    /if \(!options\.silent\) message\.success\(t\('convert\.marker\.applied'\)\)\s*\n\s*if \(!options\.keepEditing\) editMode\.value = false/,
  )
  // 多页 OMR 提示文案与功能名一致
  assert.match(convertSource, /multiPageOmr/)
})

test('applied unrecognized glyphs behave like recognized marks', () => {
  // 非编辑模式下只渲染选过候选的 glyph，避免整页碎片抢点击
  assert.match(originalPreviewSource, /const visibleSuspiciousGlyphs = computed\(\(\) => \{/)
  assert.match(originalPreviewSource, /v-if="visibleSuspiciousGlyphs\.length && isImage"/)
  assert.match(originalPreviewSource, /glyph\.glyph_id in applied/)
  // 未识别 glyph 与已识别标记统一：左键删除/恢复，右键打开候选框。
  assert.match(originalPreviewSource, /@click\.stop="handleGlyphClick\(glyph\.glyph_id, \$event\)"/)
  assert.match(originalPreviewSource, /function handleGlyphClick\(glyphId: string, event: MouseEvent\): void \{[\s\S]*?emit\('toggleDelete', glyphId\)/)
  assert.match(originalPreviewSource, /@contextmenu\.stop\.prevent="selectGlyph\(glyph\.glyph_id, \$event, true\)"/)
  assert.match(originalPreviewSource, /'source-hit--deleted': editable && isElementDeleted\(glyph\.glyph_id\)/)
  assert.match(originalPreviewSource, /sourceSheet\.value\?\.glyphs \?\? \[\]/)
  // 点击已应用的 glyph 定位到简谱，并保留选中框
  assert.match(convertSource, /async function locateGlyphInJianpu\(glyphId: string\)/)
  assert.match(convertSource, /if \(!editMode\.value\) \{\s*\n\s*void locateGlyphInJianpu\(glyphId\)/)
})

test('candidate selection only previews and commits on apply', () => {
  // 选候选是同步的本地暂存，不再触发后端修正
  assert.match(convertSource, /function selectCandidate\(sourceId: string, shape: string\): void \{/)
  assert.doesNotMatch(convertSource, /candidateOnly/)
  assert.match(
    convertSource,
    /candidateSelections\.value = \{ \.\.\.candidateSelections\.value, \[sourceId\]: shape \}/,
  )
  // 取消编辑回滚删除集合与候选选择
  assert.match(
    convertSource,
    /candidateSelections\.value = \{ \.\.\.\(store\.currentPage\?\.recognitionCandidateSelections \?\? \{\}\) \}/,
  )
  // 计数改为「已编辑」，覆盖删除与候选两种改动
  assert.match(convertSource, /const editedCount = computed\(/)
  assert.match(originalPaneSource, /t\('convert\.marker\.editedCount', \{ count: editedCount \}\)/)
  // 删除优先于候选：删除时暂存候选，恢复后可以继续应用同一候选。
  assert.match(convertSource, /if \(deletedEntityIds\.value\.has\(sourceId\)\) continue/)
  assert.doesNotMatch(convertSource, /delete selections\[sourceId\]/)
  assert.match(convertSource, /const retainedDeletedCandidates = Object\.fromEntries\(/)
  assert.match(convertSource, /recognitionCandidateSelections: savedCandidateSelections/)
})

test('left click in edit mode toggles deletion without selecting the mark', () => {
  // 编辑态左键只切换删除：如果同时发 selectSource，蓝色选中轮廓会盖住红色删除虚线
  assert.match(
    originalPreviewSource,
    /if \(entity\) \{[\s\S]*?emit\('toggleDelete', sourceId\)/,
  )
  const toggle = originalPreviewSource.slice(
    originalPreviewSource.indexOf("emit('toggleDelete', sourceId)"),
    originalPreviewSource.indexOf('selectSource(sourceId, event)', originalPreviewSource.indexOf("emit('toggleDelete', sourceId)")),
  )
  assert.match(toggle, /\breturn\b/)
  // 删除虚线层必须在命中层之上
  assert.match(
    originalPreviewSource,
    /\.deleted-mark-layer \{[\s\S]*?z-index:\s*2;/,
  )
  // 已删除标记即使被选中也保持删除色
  assert.match(
    originalPreviewSource,
    /\.source-hit\.selected\.source-hit--deleted \+ \.source-hit-outline \{[\s\S]*?var\(--danger\)/,
  )
})

test('marker edit mode keeps the original overlay and clicks semantic hit paths without boxes', () => {
  assert.match(originalPreviewSource, /class="source-hit-layer"\s+:class="\{ editing: editable \}"/)
  assert.match(originalPreviewSource, /\.glyph-source-hit-layer\s*\{[\s\S]*?z-index:\s*0;/)
  assert.match(originalPreviewSource, /\.source-hit-layer\.editing \.source-hit--disabled\s*\{[\s\S]*?pointer-events:\s*none;/)
  // 命中层用宽描边扩大点击热区，视觉高亮由独立的细线层绘制，两者解耦
  assert.match(
    originalPreviewSource,
    /\.source-hit \{[\s\S]*?stroke-width:\s*6;[\s\S]*?pointer-events:\s*all;/,
  )
  assert.match(
    originalPreviewSource,
    /\.source-hit-outline \{[\s\S]*?stroke-width:\s*2;[\s\S]*?pointer-events:\s*none;/,
  )
  assert.match(originalPreviewSource, /@click\.stop="handleSourceClick\(element\.source_id, \$event\)"/)
  assert.match(originalPreviewSource, /@keydown\.enter\.prevent="selectSource\(element\.source_id, \$event\)"/)
  assert.match(originalPreviewSource, /class="marker-editor-anchor"/)
  assert.match(originalPaneSource, /template #marker-editor/)
  assert.match(originalPreviewSource, /\.source-hit-layer\.editing \.source-hit\.source-hit--glyph:hover[\s\S]*?var\(--warning\)/)
  assert.match(originalPreviewSource, /\.source-hit-layer\.editing \.source-hit\.selected:not\(\.source-hit--deleted\)[\s\S]*?var\(--accent\)/)
  // 候选面板是独立组件：已识别标记与漏识别 glyph 共用同一套候选项渲染
  assert.match(originalPaneSource, /<MarkerInspector[\s\S]*?:candidates="selectedEntityCandidates"/)
  assert.match(originalPaneSource, /<MarkerInspector[\s\S]*?:candidates="selectedGlyphCandidates"/)
  assert.match(markerInspectorSource, /<RecognitionSymbol\s+:shape="candidate\.shape"/)
  // 简洁候选列表保留可读的无障碍名称、置信度与明确的选中状态
  assert.match(markerInspectorSource, /:aria-label="`\$\{index \+ 1\}\. \$\{labelFor\(candidate\.shape\)\}, \$\{formatScorePercent\(candidate\.score\)\}`"/)
  assert.match(markerInspectorSource, /class="candidate-row__score"/)
  assert.match(markerInspectorSource, /class="candidate-row__check"/)
  assert.match(shapeDescriptorSource, /export function shapeVariantKey/)
  assert.match(shapeDescriptorSource, /export function candidateMatchesTag/)
  assert.match(convertSource, /candidateMatchesTag\(candidate\.shape, entity\.tag, entity\.shape\)/)
  assert.match(convertSource, /candidateMatchesTag\(candidate\.shape, glyph\.tag, glyph\.shape\)/)
  assert.match(originalPreviewSource, /appliedCandidateSelections \?\? \{\}/)
  assert.match(originalPreviewSource, /:mask="`url\(#\$\{overlayMaskId\}\)`"/)
  assert.match(originalPreviewSource, /maskUnits="userSpaceOnUse"\s+x="0"\s+y="0"/)
  assert.match(originalPreviewSource, /maskContentUnits="userSpaceOnUse"\s+mask-type="luminance"/)
  assert.match(originalPreviewSource, /<RecognitionSymbol/)
  assert.match(convertSource, /selectedGlyphId\.value = ''/)
  assert.match(originalPreviewSource, /\.source-hit-layer\.editing \.source-hit:hover/)
  assert.doesNotMatch(originalPreviewSource, /<rect[\s\S]*?class="entity-box"/)
  assert.doesNotMatch(originalPreviewSource, /\.entity-box\s*\{/)
  assert.match(originalPreviewSource, /dimmed: showOverlay && canShowOverlay/)
})

test('stacked 4/8 keeps its label in the time signature inspector', async () => {
  const descriptor = await importTranspiledTypeScript(path.resolve(
    here,
    '../src/renderer/src/utils/shapeDescriptor.ts',
  ))
  assert.equal(descriptor.candidateMatchesTag('TIME_FOUR_EIGHT', 'time-whole'), true)
  assert.equal(descriptor.shapeVariantText('TIME_FOUR_EIGHT'), '4/8')
})

test('marker inspector has specific names for dynamics and accidentals', async () => {
  const descriptor = await importTranspiledTypeScript(path.resolve(
    here,
    '../src/renderer/src/utils/shapeDescriptor.ts',
  ))
  const expected = {
    DYNAMICS_F: 'dynamicF',
    DYNAMICS_SFZ: 'dynamicSFZ',
    FLAT: 'accidentalFlat',
    NATURAL: 'accidentalNatural',
    DOUBLE_SHARP: 'accidentalDoubleSharp',
    KEY_SHARP_2: 'keyD',
    KEY_FLAT_1: 'keyF',
    KEY_CANCEL: 'keyC',
    TENUTO: 'articulationTenuto',
    MARCATO_BELOW: 'articulationMarcato',
    STACCATO: 'articulationStaccato',
  }
  for (const [shape, key] of Object.entries(expected)) {
    assert.equal(descriptor.shapeVariantKey(shape), key)
  }
})

test('applied deleted source ids display their marks only with the overlay enabled', () => {
  assert.match(originalPaneSource, /:applied-deleted-source-ids="appliedDeletedSourceIds"/)
  assert.match(convertSource, /const appliedDeletedSourceIds = computed\(\(\) => store\.currentPage\?\.deletedSourceIds \?\? \[\]\)/)
  assert.match(originalPreviewSource, /appliedDeletedSourceIds\?: string\[\]/)
  assert.match(originalPreviewSource, /class="deleted-mark-layer"/)
  assert.match(originalPreviewSource, /v-if="showOverlay && canShowOverlay && deletedMarkElements\.length > 0"\s+class="deleted-mark-layer"/)
  // 待删除标记用主题危险色的虚线覆盖层，且不参与点击
  assert.match(originalPreviewSource, /\.deleted-mark \{[\s\S]*?var\(--danger\)[\s\S]*?stroke-dasharray: 5 3;/)
  assert.match(originalPreviewSource, /\.deleted-mark-layer \{[\s\S]*?pointer-events: none;/)
})


test('applied glyph selection respects exact source ids and invalid anchors', () => {
  const { appliedGlyphSourceId } = createLoader()('utils/sourceAnchorSelection.ts')
  const anchors = [{ source_id: 's1:g70' }, { source_id: 's2:g7' }, { source_id: 's1:g7', valid: false }]
  assert.equal(appliedGlyphSourceId(anchors, 's1:g7'), undefined)
  anchors.push({ source_id: 's1:g7__ornament' })
  assert.equal(appliedGlyphSourceId(anchors, 's1:g7'), 's1:g7__ornament')
  anchors.push({ source_id: 's1:g7' })
  assert.equal(appliedGlyphSourceId(anchors, 's1:g7'), 's1:g7')
})

test('a delayed source map body cannot replace the markers of the next page', async () => {
  const { effectScope, reactive, nextTick } = await import('vue')
  const oldBody = Promise.withResolvers()
  const reading = Promise.withResolvers()
  const serialize = width => JSON.stringify({ version: 3, sheets: [{ width }] })
  const load = createLoader({
    '../api/correct': {},
    '../api/client': {
      fetchFileBlob: async id => ({
        data: { text: () => {
          if (id === 'new') return Promise.resolve(serialize(222))
          reading.resolve()
          return oldBody.promise
        } },
      }),
    },
  })
  const props = reactive({ sourceMapFileId: 'old' })
  const scope = effectScope()
  try {
    const { sourceSheet } = scope.run(() => load('composables/useSourceMarkers.ts').useSourceMarkers({ props }))
    await reading.promise
    props.sourceMapFileId = 'new'
    await nextTick()
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(sourceSheet.value.width, 222)
    oldBody.resolve(serialize(111))
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(sourceSheet.value.width, 222)
  } finally {
    scope.stop()
  }
})

test('recognition glyphs preserve font codepoints, key signatures and marker variants', () => {
  const { smuflCharacter, symbolText } = createLoader()('utils/recognitionGlyph.ts')
  assert.equal(smuflCharacter('G_CLEF'), String.fromCodePoint(0xE050))
  assert.equal(smuflCharacter('STACCATISSIMO_BELOW'), String.fromCodePoint(0xE4A7))
  assert.equal(smuflCharacter('WHOLE_NOTE_SMALL'), smuflCharacter('WHOLE_NOTE'))
  for (const [shape, expected] of Object.entries({
    KEY_FLAT_3: '♭♭♭', KEY_SHARP_4: '♯♯♯♯', TIME_FOUR_EIGHT: '4/8', DIGIT_0: '0',
    DYNAMICS_FF: 'ff', PLUCK_I: 'i', TURN_INVERTED: '𝆗', SLUR_ABOVE: '⌒',
    G_CLEF_8VB: '𝄞', STACCATO_BELOW: '·', UNKNOWN: '♪',
  })) assert.equal(symbolText(shape), expected, shape)
})

test('staccatissimo variants can be selected as articulations, never as ornaments', () => {
  const descriptor = createLoader()('utils/shapeDescriptor.ts')
  for (const shape of ['STACCATISSIMO', 'STACCATISSIMO_BELOW']) {
    assert.equal(descriptor.candidateMatchesTag(shape, 'articulation'), true)
    assert.equal(descriptor.candidateMatchesTag(shape, 'ornament'), false)
  }
})

test('分谱校对提示在重新转写时保留，重新识别成功后清除', async () => {
  const load = createLoader()
  const { transcribePage } = load('composables/recognition/transcriptionPage.ts')
  const { recognitionStatus } = load('utils/recognitionResults.ts')
  const warning = { key: 'warning.movementParts', params: { index: 2, before: 2, after: 3 } }
  const doc = { jianpu_text: '1=C\n4/4\nw1 |', warnings: [{ key: 'warning.slurs' }] }
  const page = { status: 'completed', errorMessage: [warning], svgFileIds: [], inputFileName: 'score.png' }
  const refreshed = await transcribePage(page, doc, undefined, false, false)
  assert.equal(refreshed.status, 'completed')
  assert.equal(recognitionStatus(refreshed), 'review')
  assert.equal(recognitionStatus({ ...refreshed, status: 'failed' }), 'failed')
  const result = { ...doc, warnings: [], musicxml_file_id: 'xml', render_pages: [] }
  const recognized = await transcribePage(refreshed, doc, result, false, false)
  assert.equal(recognitionStatus(recognized), 'completed')
})

test('inspection marks support context menu but never toggle deletion', () => {
  const click = originalPreviewSource.slice(
    originalPreviewSource.indexOf('function handleSourceClick('),
    originalPreviewSource.indexOf('return { selectSource, handleSourceClick'),
  )
  assert.match(click, /if \(entity\?\.tag === 'inspection'\) return[\s\S]*emit\('toggleDelete', sourceId\)/)
  assert.match(originalPreviewSource, /@contextmenu.stop.prevent="selectSource\(element.source_id, \$event\)"/)
})

test('Copista navigation never substitutes nearby notes or the first beam member', () => {
  const { markerTargets } = createLoader({ '../api/client': {}, '../api/correct': {} })('composables/useSourceMarkers.ts')
  const note = { source_id: 'n', shape: 'NOTEHEAD_BLACK', hit_path: 'M0 0Z' }
  const inspections = [
    { source_id: 'bar', approximate: true, target_ids: ['n'] },
    { source_id: 'beam', target_ids: ['n', 'other'] },
  ].map(mark => ({ ...mark, tag: 'inspection', hit_path: 'M1 1Z' }))
  const sheet = { elements: [note], inspections }
  const ids = new Set(['n', 'other'])
  const edit = { editable: true, entities: inspections }
  assert.deepEqual(markerTargets({}, sheet, ids, new Set()), [note])
  assert.deepEqual(markerTargets({}, sheet, ids, ids), [])
  assert.deepEqual(markerTargets(edit, sheet, ids, ids).map(m => m.source_id), ['bar', 'beam', 'n'])
  assert.match(originalPreviewSource, /emit\('selectSource', sourceId\)/)
  assert.doesNotMatch(originalPreviewSource, /mark\?\.target/)
})

test('Copista places notes above spanning curves and shields passive ink without changing Audiveris', () => {
  const { markerLayers } = createLoader({ '../api/client': {}, '../api/correct': {} })('composables/useSourceMarkers.ts')
  const note = { shape: 'NOTEHEAD_BLACK', hit_path: 'M0 0Z' }
  const slur = { shape: 'SLUR', hit_path: 'M0 2Z' }
  const bar = { hit_path: 'M1 1Z' }
  const entries = [note, slur]
  assert.deepEqual(markerLayers(entries, true, [bar]), [
    { mask: '', marks: [slur] }, { mask: bar.hit_path, marks: [note] },
  ])
  assert.deepEqual(markerLayers(entries, false), [{ mask: '', marks: entries }])
  assert.deepEqual(markerLayers(entries, true)[1].mask, '')
})

test('Copista contours omit shared edges and retain holes and separate islands', () => {
  const { inkContour, overlayRuns } = createLoader()('utils/copistaContour.ts')
  const green = [0, 137, 68, 255]
  const clear = [0, 0, 0, 0]
  const image = { width: 3, height: 3, data: [
    green, green, green, green, clear, green, green, green, green,
  ].flat() }
  const runs = overlayRuns(image, 5, 7)
  assert.equal(inkContour(runs), 'M5 7H8M6 8H7M6 9H7M5 10H8M5 7V10M8 7V10M6 8V9M7 8V9')
  assert.equal(inkContour('M0 0h2v1h-2ZM0 1h2v1h-2Z'), 'M0 0H2M0 2H2M0 0V2M2 0V2')
  assert.equal(inkContour('M0 0L2 3Z'), 'M0 0L2 3Z')
  assert.equal(overlayRuns({ width: 3, height: 1, data: [...green, 19, 37, 195, 255, ...green] }, 0, 0),
    'M0 0h1v1h-1ZM2 0h1v1h-1Z')
})

test('same-page overlay replacement invalidates the previous review image before loading', async () => {
  const vue = await import('vue')
  const pending = Promise.withResolvers()
  const load = createLoader({
    vue: { ...vue, onUnmounted: vue.onScopeDispose },
    '../../api/client': {
      fetchFileBlob: async id => id === 'old' ? { data: new Blob(['old']) } : pending.promise,
    },
    '../../api/recognition': {},
  })
  const props = vue.reactive({ fileId: 'same', overlayFileId: 'old' })
  const scope = vue.effectScope()
  try {
    const { overlayBlob, overlayImgUrl } = scope.run(() =>
      load('composables/preview/useSourceOverlay.ts').useSourceOverlay({ props, isImage: vue.ref(true) }))
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(await overlayBlob.value.text(), 'old')
    props.overlayFileId = 'new'
    await vue.nextTick()
    assert.equal(overlayImgUrl.value, '')
    assert.equal(overlayBlob.value, undefined)
    pending.resolve({ data: new Blob(['new']) })
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(await overlayBlob.value.text(), 'new')
  } finally {
    scope.stop()
  }
})
