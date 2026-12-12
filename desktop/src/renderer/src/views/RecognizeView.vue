<template>
  <div class="recognize-view">
    <div class="rv-header">
      <div class="rv-title">
        <h2>{{ t('recognize.header.title') }}</h2>
      </div>
      <div class="rv-header-actions">
        <div
          ref="qqWrapRef"
          class="rv-qq"
        >
          <button
            type="button"
            class="rv-website"
            :class="{ active: qqOpen }"
            :title="t('recognize.qq.joinTooltip')"
            @click="toggleQq"
          >
            <n-icon size="16">
              <ChatbubblesOutline />
            </n-icon>
            <span>{{ t('recognize.qq.groupButton') }}</span>
          </button>
          <transition name="rv-qqpop">
            <div
              v-if="qqOpen"
              class="rv-qq-card"
            >
              <div class="rv-qq-card-head">
                <span class="rv-qq-dot" />
                <span class="rv-qq-heading">{{ t('recognize.qq.heading') }}</span>
              </div>
              <div class="rv-qq-qr">
                <img
                  src="../assets/qq-group.jpg"
                  :alt="t('recognize.qq.qrAlt')"
                >
              </div>
              <div class="rv-qq-title">
                {{ t('recognize.qq.scanToJoin') }}
              </div>
              <div class="rv-qq-sub">
                {{ t('recognize.qq.subtitle') }}
              </div>
            </div>
          </transition>
        </div>
        <button
          type="button"
          class="rv-website"
          :title="t('recognize.header.websiteTitle')"
          @click="openWebsite"
        >
          <n-icon size="16">
            <GlobeOutline />
          </n-icon>
          <span>{{ t('recognize.header.websiteButton') }}</span>
        </button>
        <button
          type="button"
          class="rv-website"
          :title="t('recognize.header.githubTitle')"
          @click="openGithub"
        >
          <n-icon size="16">
            <LogoGithub />
          </n-icon>
          <span>{{ t('recognize.header.githubButton') }}</span>
        </button>
      </div>
    </div>

    <div
      class="dashboard-grid"
      :class="{ 'dashboard-grid--busy': store.activePageTaskCount }"
    >
      <!-- 智能识别 -->
      <div class="dashboard-card card-recognition">
        <div class="card-header">
          <div class="card-title">
            {{ t('recognize.card.recognition') }}
          </div>
          <div class="card-header-right">
            <n-select
              v-if="store.batches.length > 1"
              :value="store.currentBatchId"
              :options="batchOptions"
              size="small"
              class="batch-select"
              @update:value="store.selectBatch($event)"
            />
            <div
              v-if="store.pageCount"
              class="page-nav"
            >
              <n-button
                size="small"
                quaternary
                :disabled="!store.canPrevPage"
                @click="store.prevPage()"
              >
                <template #icon>
                  <n-icon><ChevronBackOutline /></n-icon>
                </template>
              </n-button>
              <span class="page-indicator">{{ currentBatchLocalIndex + 1 }} / {{ store.pageCount }}</span>
              <n-button
                size="small"
                quaternary
                :disabled="!store.canNextPage"
                @click="store.nextPage()"
              >
                <template #icon>
                  <n-icon><ChevronForwardOutline /></n-icon>
                </template>
              </n-button>
            </div>
          </div>
        </div>
        <div class="card-body">
          <file-uploader @uploaded="onFileUploaded" />
          <n-progress
            v-if="store.activePageTaskCount"
            type="line"
            :percentage="overallProgressPercent"
            :indicator-placement="'inside'"
            processing
            class="rv-progress"
          >
            {{ overallProgressText }}
          </n-progress>
        </div>
        <div class="card-footer">
          <n-button
            type="primary"
            size="small"
            :loading="recognizeButtonLoading"
            :disabled="recognizeButtonDisabled"
            @click="recognize"
          >
            <template #icon>
              <n-icon><ScanOutline /></n-icon>
            </template>
            {{ recognizeButtonText }}
          </n-button>
          <n-button
            size="small"
            :loading="store.activePageTaskCount > 0"
            :disabled="!pendingRecognizableCount"
            secondary
            @click="recognizeAllPages"
          >
            <template #icon>
              <n-icon><FlashOutline /></n-icon>
            </template>
            {{ t('recognize.toolbar.recognizeAll') }}
          </n-button>
          <div class="ai-switch">
            <span>{{ t('recognize.toolbar.aiVision') }}</span>
            <n-switch
              v-model:value="aiVisionEnabled"
              size="small"
            />
          </div>
          <div
            v-if="showInstrumentMode"
            class="instrument-select"
          >
            <span>{{ t('recognize.toolbar.instrumentMode') }}</span>
            <n-select
              v-model:value="instrumentProfile"
              :options="instrumentOptions"
              size="small"
              class="instrument-select-control"
            />
          </div>
          <n-button
            v-if="store.currentBatchPages.some((page) => page.status === 'transcription_pending')"
            size="small"
            secondary
            :disabled="store.isBusy || store.backgroundTaskCount > 0"
            @click="retryBatchTranscription"
          >
            {{ t('recognize.transcription.retry') }}
          </n-button>
          <n-button
            v-if="activePublicationError"
            size="small"
            secondary
            @click="emit('review-publication', activePublicationError)"
          >
            {{ t('recognize.publication.review') }}
          </n-button>
          <span
            v-if="selectedPageCount"
            class="selection-count"
          >{{ t('recognize.selection.count', { n: selectedPageCount }) }}</span>
        </div>
      </div>

      <!-- 最近上传 -->
      <div class="dashboard-card card-uploads">
        <div class="card-title">
          {{ t('recognize.card.uploads') }}
        </div>
        <div
          v-if="store.currentBatchPages.length"
          class="uploads-list"
        >
          <div
            v-for="page in store.currentBatchPages"
            :key="page.id"
            :class="['upload-card', page.status, {
              active: page.id === store.currentPage?.id,
              selected: isPageSelected(page.id),
            }]"
            @click="handlePageCardClick(page)"
          >
            <n-icon
              v-if="isPageSelected(page.id)"
              size="14"
              class="upload-selected-mark"
            >
              <CheckmarkCircleOutline />
            </n-icon>
            <button
              v-if="page.status === 'failed' && !page.inputFileId"
              class="upload-reupload"
              type="button"
              :title="t('recognize.uploads.reupload')"
              @click.stop="reuploadForPage(page)"
            >
              <n-icon size="12">
                <CloudUploadOutline />
              </n-icon>
            </button>
            <button
              v-else
              class="upload-del"
              type="button"
              :disabled="page.status === 'processing'"
              @click.stop="removePageById(page.id)"
            >
              <n-icon size="12">
                <CloseOutline />
              </n-icon>
            </button>
            <div class="upload-thumb">
              <img
                v-if="props.active && previewUrls[page.inputFileId]"
                :src="previewUrls[page.inputFileId]"
                :alt="page.inputFileName"
                loading="lazy"
                decoding="async"
              >
              <n-icon
                v-else
                size="24"
                class="upload-icon"
              >
                <DocumentOutline />
              </n-icon>
            </div>
            <div
              class="upload-info"
              :title="page.errorMessage.map(present).join(' · ')"
            >
              <span class="upload-name">{{ page.inputFileName }}</span>
              <div class="upload-info-footer">
                <span :class="['upload-status', page.status]">{{ statusText(page) }}</span>
                <div
                  v-if="canRotateImage(page)"
                  class="upload-rotate"
                  @click.stop
                >
                  <button
                    type="button"
                    class="upload-rotate-btn"
                    :title="t('recognize.uploads.rotateLeft')"
                    :aria-label="t('recognize.uploads.rotateLeft')"
                    :disabled="page.status === 'processing' || isRotatingPage(page.id)"
                    @click.stop="rotatePageImage(page, 'left')"
                  >
                    <n-icon size="12">
                      <ArrowUndoOutline />
                    </n-icon>
                  </button>
                  <button
                    type="button"
                    class="upload-rotate-btn"
                    :title="t('recognize.uploads.rotateRight')"
                    :aria-label="t('recognize.uploads.rotateRight')"
                    :disabled="page.status === 'processing' || isRotatingPage(page.id)"
                    @click.stop="rotatePageImage(page, 'right')"
                  >
                    <n-icon size="12">
                      <ArrowRedoOutline />
                    </n-icon>
                  </button>
                </div>
              </div>
            </div>
            <div
              v-if="page.status === 'processing'"
              class="upload-mini-progress"
            >
              <span :style="{ width: `${Math.max(4, pageRecognitionPercent(page))}%` }" />
            </div>
          </div>
        </div>
        <div
          v-else
          class="uploads-empty"
        >
          <n-icon
            size="32"
            class="empty-icon"
          >
            <CloudUploadOutline />
          </n-icon>
          <span>{{ t('recognize.uploads.empty') }}</span>
        </div>
      </div>

      <div class="dashboard-card card-recognition-log">
        <RecognitionTimeline
          :active="props.active"
          :batch-id="store.currentPage?.historyBatchId ?? null"
          :page-id="store.currentPage?.historyPageId ?? null"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { notice, errorNotice, distinctMessages, type LocalizedMessage, type Notice } from '../i18n/notice'
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { pipelineApi } from '../api/pipeline'
import { convertApi } from '../api/convert'
import { buildBatchPersistenceSnapshot } from '../utils/historySavePayload'
import {
  musicXmlBatchExpectation,
  planMusicXmlBatch,
  readyMusicXmlBatch,
  sameMusicXmlBatchSources,
  type ReadyMusicXmlPage,
} from '../utils/musicXmlBatch'
import { renderApi } from '../api/render'
import { syntaxApi } from '../api/syntax'
import { aiApi } from '../api/ai'
import { tasksApi } from '../api/tasks'
import { historyApi } from '../api/history'
import { filesApi, type ImageRotationDirection } from '../api/files'
import { notationApi } from '../api/notation'
import { ApiError, fetchImageThumbnailBlob, fetchPdfPageBlob, requireData } from '../api/client'
import { isRenderAborted } from '../utils/renderAbort'
import type {
  AiTranscribeResponse,
  AiTranscribedPage,
  HistoryBatch,
  HistoryBatchSaveRequest,
  HistoryPage,
  InstrumentProfile,
  InstrumentProfileCatalog,
  PipelineResponse,
  TaskStatusEvent,
  TaskResultResponse,
  SyntaxDiagnostic,
} from '../models/types'
import type { TaskPage, TaskPageStatus } from '../stores/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { hashJianpuText } from '../utils/jianpuTextState'
import {
  composeJianpuPageText,
  ensureRecognizedPageTempoHeader,
  ensureRecognizedTempoHeader,
  restoreJianpuPageText,
} from '../utils/jianpuPageSections'
import {
  buildBatchRenderRequests,
  renderResponsePageOcrTexts,
} from '../utils/batchRender'
import {
  buildHistoryBatchSnapshot,
  isRecognitionBatchReadyForRender,
  recognitionBatchPagesForPage,
} from '../utils/recognitionHistory'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import {
  clearLiveRecognitionPage,
  getLiveRecognitionHistoryPageId,
  isLiveRecognitionSubmitting,
  liveRecognitionTaskPatch,
  registerLiveRecognitionPage,
  trackLiveRecognitionSubmission,
  updateLiveRecognitionPage,
} from '../utils/liveRecognitionState'
import { useFileUpload } from '../composables/useFileUpload'
import { uploadedInputPages } from '../utils/uploadedInput'
import {
  jianpuLayoutConfigKey,
  resolveJianpuLayoutConfig,
} from '../utils/jianpuLayout'
import type { UploadedInputPage } from '../models/types'
import FileUploader from '../components/FileUploader.vue'
import RecognitionTimeline from '../components/RecognitionTimeline.vue'
import { recognitionApi } from '../api/recognition'
import { useRecognitionStore } from '../stores/recognition'
import {
  ScanOutline,
  FlashOutline,
  CloseOutline,
  ChevronBackOutline,
  ChevronForwardOutline,
  CheckmarkCircleOutline,
  CloudUploadOutline,
  DocumentOutline,
  GlobeOutline,
  LogoGithub,
  ChatbubblesOutline,
  ArrowUndoOutline,
  ArrowRedoOutline,
} from '@vicons/ionicons5'
import { NButton, NIcon, NProgress, NSelect, NSwitch, useMessage } from 'naive-ui'
import { t, present } from '../i18n'

type RecognitionMode = 'omr' | 'ai'

interface RecognitionTarget {
  pageId: string
  inputFileName: string
  inputFileId: string
  instrumentProfile: InstrumentProfile
}

interface PageResult {
  input_file_name: string
  input_file_id: string
  musicxml_file_id: string
  jianpu_text: string
  ocr_text: string
  svg_file_id: string
  overlay_svg_file_id: string
  overlay_file_id?: string
  source_map_file_id?: string
  text_hash?: string
  text_anchors?: PipelineResponse['text_anchors']
  text_anchor_baseline_text?: string
  text_anchor_baseline_anchors?: PipelineResponse['text_anchors']
  text_attachments?: PipelineResponse['text_attachments']
  status: string
  error_message: LocalizedMessage[]
  omr_file_id?: string
  musicxml_text?: string
}

const store = useWorkspaceStore()
const log = useLogStore()
const settings = useSettingsStore()
const message = useMessage()

const WEBSITE_URL = 'https://www.score-trans.com'
function openWebsite(): void {
  void window.api.openExternal(WEBSITE_URL)
}

const GITHUB_URL = 'https://github.com/Queen405/score_trans'
function openGithub(): void {
  void window.api.openExternal(GITHUB_URL)
}

const qqOpen = ref(false)
const qqWrapRef = ref<HTMLElement | null>(null)
function toggleQq(): void {
  qqOpen.value = !qqOpen.value
}
function onQqDocClick(e: MouseEvent): void {
  const el = qqWrapRef.value
  if (!qqOpen.value || !el) return
  if (!e.composedPath().includes(el)) qqOpen.value = false
}
watch(qqOpen, (open) => {
  if (open) document.addEventListener('click', onQqDocClick)
  else document.removeEventListener('click', onQqDocClick)
})
onUnmounted(() => document.removeEventListener('click', onQqDocClick))

// 暂时隐藏乐器模式入口（仅界面，实现与后端 instrument_profile 参数完整保留）。
// 恢复显示：把这里改回 true 即可，无需改动其它代码。
const showInstrumentMode: boolean = false

const aiVisionEnabled = ref(false)
const instrumentProfile = ref<InstrumentProfile>('general')
const instrumentCatalogs = ref<InstrumentProfileCatalog[]>([])
const selectedPageIds = ref<Set<string>>(new Set())
const rotatingPageIds = ref<Set<string>>(new Set())
const reupload = useFileUpload()
type PublicationStatus =
  | { phase: 'checking' }
  | { phase: 'blocked'; errorCount: number; firstError: SyntaxDiagnostic }
  | { phase: 'failed'; detail: LocalizedMessage }
  | { phase: 'done'; warningCount: number }

const batchRenderInFlight = new Map<string, Promise<void>>()
const publicationStatuses = reactive(new Map<string, { revision: string; status: PublicationStatus }>())
const readyOmrPages = new Map<string, ReadyMusicXmlPage>()
const omrFinalizationInFlight = new Map<string, Promise<void>>()
const ownedTaskIds = new Set<string>()
const resumingTaskIds = new Set<string>()
const recognitionWaitControllers = new Set<AbortController>()
const ownedLiveRecognitionPageIds = new Set<string>()
let recognitionUnmounted = false

function registerOwnedLiveRecognitionPage(pageId: string, historyPageId: number | null): void {
  registerLiveRecognitionPage(pageId, historyPageId)
  if (historyPageId) ownedLiveRecognitionPageIds.add(pageId)
}

function clearOwnedLiveRecognitionPage(pageId: string): void {
  ownedLiveRecognitionPageIds.delete(pageId)
  clearLiveRecognitionPage(pageId)
}

const instrumentOptions = computed(() => {
  const profiles = instrumentCatalogs.value.length
    ? instrumentCatalogs.value
    : [
        { id: 'general', name: '普通' },
        { id: 'erhu', name: '二胡' },
        { id: 'ruan', name: '阮' },
        { id: 'guzheng', name: '古筝' },
      ]
  return profiles.map((profile) => ({
    label: profile.name,
    value: profile.id,
  }))
})

onMounted(async () => {
  try {
    instrumentCatalogs.value = await requireData(notationApi.listInstrumentProfiles())
  } catch (error: unknown) {
    log.addLog(notice('recognize.log.loadInstrumentFailed', { detail: errorNotice(error) }), 'warn')
  }
})

const props = withDefaults(defineProps<{
  active?: boolean
}>(), {
  active: true,
})
const emit = defineEmits<{ 'review-publication': [diagnostic: SyntaxDiagnostic] }>()

const activePublicationError = computed<SyntaxDiagnostic | null>(() => {
  const batchId = store.currentBatchId
  const pages = store.currentBatchPages
  if (!batchId || pages.some((page) => page.manualJianpu)
    || !isRecognitionBatchReadyForRender(pages.map((page) => page.status))) return null
  const state = publicationStatuses.get(batchId)
  if (state?.status.phase === 'blocked' && state.revision === publicationInputRevision(batchId)) {
    return state.status.firstError
  }
  return null
})

function publicationStatusText(state: PublicationStatus): Notice {
  switch (state.phase) {
    case 'blocked': return notice('recognize.publication.blocked', { n: state.errorCount, detail: state.firstError.message })
    case 'failed': return notice('recognize.publication.failed', { detail: state.detail })
    case 'done': return state.warningCount
      ? notice('recognize.publication.doneWithWarnings', { n: state.warningCount })
      : notice('recognize.publication.done')
    case 'checking': return notice('recognize.publication.checking')
  }
}

const recognitionTimeline = useRecognitionStore()
onMounted(() => { void recognitionTimeline.start() })
onUnmounted(() => recognitionTimeline.stop())

const previewUrls = ref<Record<string, string>>({})

function prunePreviewUrls(keep: ReadonlySet<string>): void {
  for (const [fileId, url] of Object.entries(previewUrls.value)) {
    if (keep.has(fileId)) continue
    URL.revokeObjectURL(url)
    delete previewUrls.value[fileId]
  }
}

watch(
  () => props.active
    ? [...new Set(
      store.currentBatchPages
        .filter((page) => page.inputFileId && isPreviewable(page.inputFileName))
        .map((page) => page.inputFileId),
    )].join('|')
    : '',
  async (joinedFileIds, _previous, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const fileIds = new Set(joinedFileIds ? joinedFileIds.split('|') : [])
    prunePreviewUrls(fileIds)
    if (!joinedFileIds) return

    const pdfIds = new Set(
      store.currentBatchPages
        .filter((page) => /\.pdf$/i.test(page.inputFileName))
        .map((page) => page.inputFileId),
    )
    for (const fileId of fileIds) {
      if (previewUrls.value[fileId]) continue
      const result = pdfIds.has(fileId)
        ? await fetchPdfPageBlob(fileId, { pageIndex: 0, targetWidth: 480, rotation: 0 }, controller.signal)
        : await fetchImageThumbnailBlob(fileId, controller.signal)
      if (controller.signal.aborted) return
      if (!result.error) previewUrls.value[fileId] = URL.createObjectURL(result.data)
    }
  },
  { immediate: true },
)

onUnmounted(() => prunePreviewUrls(new Set()))

onUnmounted(() => {
  recognitionUnmounted = true
  for (const controller of recognitionWaitControllers) controller.abort()
  recognitionWaitControllers.clear()
  for (const pageId of ownedLiveRecognitionPageIds) clearLiveRecognitionPage(pageId)
  ownedLiveRecognitionPageIds.clear()
})

const batchOptions = computed(() =>
  store.batches.map((b, i) => ({
    label: b.sealed
      ? t('recognize.batch.sealed', { n: i + 1, label: b.label })
      : t('recognize.batch.draft', { label: b.label }),
    value: b.id,
  })),
)
const currentBatchLocalIndex = computed(() =>
  store.currentBatchPages.indexOf(store.currentPage!),
)
const activePages = computed(() => store.currentBatchPages.filter((page) => page.status === 'processing'))
const pendingRecognizableCount = computed(() => store.currentBatchPages.filter((page) => isStartablePage(page)).length)
const selectedPages = computed(() =>
  store.currentBatchPages.filter((page) => selectedPageIds.value.has(page.id)),
)
const selectedPageCount = computed(() => selectedPages.value.length)
const selectedProcessingCount = computed(() =>
  selectedPages.value.filter((page) => page.status === 'processing').length,
)
const recognizeTargetPages = computed(() => {
  const selectedStartable = selectedPages.value.filter((page) => isStartablePage(page))
  if (selectedPages.value.length) return selectedStartable
  const page = store.currentPage
  return page && isStartablePage(page) ? [page] : []
})
const recognizeButtonLoading = computed(() =>
  selectedPages.value.length
    ? selectedProcessingCount.value > 0 && recognizeTargetPages.value.length === 0
    : store.currentPage?.status === 'processing',
)
const recognizeButtonDisabled = computed(() => recognizeTargetPages.value.length === 0)
const recognizeButtonText = computed(() =>
  selectedPages.value.length
    ? t('recognize.toolbar.recognizeSelected', { n: recognizeTargetPages.value.length || selectedPages.value.length })
    : t('recognize.toolbar.recognize'),
)
function latestPageRecognition(page: TaskPage) {
  if (page.historyPageId === null || !page.taskId) return undefined
  const event = recognitionTimeline.latestByPage.get(page.historyPageId)
  return event?.task_id === page.taskId ? event : undefined
}

function pageRecognitionPercent(page: TaskPage): number {
  const reported = latestPageRecognition(page)?.progress ?? 0
  if (page.taskProgressStatus === 'pending') return 0
  return Math.min(99, Math.max(page.progressPercent, reported))
}

const overallProgressPercent = computed(() => {
  const pages = store.currentBatchPages
  if (!pages.length) return 0
  let progress = 0
  for (const page of pages) {
    if (page.status === 'completed' || page.status === 'failed') {
      progress += 100
    } else if (page.status === 'processing') {
      progress += pageRecognitionPercent(page)
    }
  }
  return progress / pages.length
})
const overallProgressText = computed(() => {
  const pages = activePages.value
  const page = pages.find((entry) => entry.id === store.currentPage?.id) ?? pages[0]
  if (!page) return ''
  const event = latestPageRecognition(page)
  if (event?.message) {
    return pages.length > 1
      ? t('recognize.timeline.currentPageStage', { page: event.page_number, stage: event.message })
      : present(event.message)
  }
  return pages.length > 1
    ? t('recognize.progress.parallel', { n: pages.length })
    : present(page.progressMessage ?? { key: 'recognize.progress.background' })
})

watch(
  () => store.currentBatchPages
    .map((page) => `${page.id}:${page.status}:${page.taskId}`)
    .join('|'),
  () => {
    void resumeInterruptedRecognitionTasks()
  },
  { immediate: true },
)

watch(
  () => store.jianpuText,
  (text) => {
    const detected = instrumentProfileFromText(text)
    if (detected) instrumentProfile.value = detected
  },
  { immediate: true },
)

function isPreviewable(fileName: string): boolean {
  return /\.(pdf|png|jpe?g|tiff?|webp)$/i.test(fileName)
}

function isRotatableImage(fileName: string): boolean {
  return /\.(png|jpe?g|tiff?|webp|bmp)$/i.test(fileName)
}

function canRotateImage(page: TaskPage): boolean {
  return !!page.inputFileId && isRotatableImage(page.inputFileName)
}

function isRotatingPage(pageId: string): boolean {
  return rotatingPageIds.value.has(pageId)
}

async function rotatePageImage(page: TaskPage, direction: ImageRotationDirection): Promise<void> {
  if (page.status === 'processing' || isRotatingPage(page.id)) return
  const fileId = page.originalFileId || page.inputFileId
  if (!fileId) return
  const updateOriginal = !!page.originalFileId
  rotatingPageIds.value = new Set(rotatingPageIds.value).add(page.id)
  try {
    const result = await requireData(filesApi.rotate(fileId, direction))
    const patch: Partial<TaskPage> = {
      inputFileId: result.file_id,
      inputFileName: result.filename,
    }
    if (page.sourceDocumentFileId) {
      const delta = direction === 'left' ? 270 : 90
      patch.sourceRotation = ((page.sourceRotation + delta) % 360) as 0 | 90 | 180 | 270
    }
    if (updateOriginal) {
      patch.originalFileId = result.file_id
      patch.originalFileName = result.filename
    }
    if (page.historyPageId) {
      await requireData(historyApi.updatePage(page.historyPageId, {
        input_file_id: result.file_id,
        input_file_name: result.filename,
        source_rotation: patch.sourceRotation ?? page.sourceRotation,
      }))
    }
    store.patchPageById(page.id, patch)
    if (page.historyPageId) notifyHistoryUpdated()
    const label = { key: direction === 'left'
      ? 'recognize.uploads.rotateLeft'
      : 'recognize.uploads.rotateRight' }
    log.addLog(notice('recognize.log.rotated', { name: result.filename, direction: label }))
  } catch (error: unknown) {
    message.error(t('recognize.message.rotateFailed', { detail: errorNotice(error) }))
  } finally {
    const next = new Set(rotatingPageIds.value)
    next.delete(page.id)
    rotatingPageIds.value = next
  }
}

function isStartablePage(page: TaskPage): boolean {
  return !!page.inputFileId && page.status !== 'processing'
}

function statusText(page: TaskPage): string {
  if (page.status === 'processing') {
    if (page.taskProgressStatus === 'pending') return t('recognize.status.queued')
    if (page.taskProgressStatus === 'completed') return present(page.progressMessage ?? { key: 'recognize.progress.finalizingBatch' })
    const percent = pageRecognitionPercent(page)
    return percent > 0 ? `${Math.round(percent)}%` : t('recognize.status.processing')
  }
  if (page.status === 'failed' && !page.inputFileId) {
    return t('recognize.status.needReupload')
  }
  const map: Record<string, string> = {
    completed: t('recognize.status.completed'),
    transcription_pending: t('recognize.transcription.pagePending'),
    failed: t('recognize.status.failed'),
    pending: t('recognize.status.pending'),
    unrecognized: t('recognize.status.unrecognized'),
  }
  return map[page.status] ?? ''
}

function isPageSelected(pageId: string): boolean {
  return selectedPageIds.value.has(pageId)
}

function handlePageCardClick(page: TaskPage): void {
  store.selectPageById(page.id)
  const next = new Set(selectedPageIds.value)
  if (next.has(page.id)) {
    next.delete(page.id)
  } else {
    next.add(page.id)
  }
  selectedPageIds.value = next
}

function removePageSelection(pageId: string): void {
  if (!selectedPageIds.value.has(pageId)) return
  const next = new Set(selectedPageIds.value)
  next.delete(pageId)
  selectedPageIds.value = next
}

function removePageById(pageId: string): void {
  const idx = store.pages.findIndex((p) => p.id === pageId)
  if (idx < 0) return
  const page = store.pages[idx]!
  if (page.status === 'processing') {
    message.warning(t('recognize.message.removeProcessingPage'))
    return
  }
  removePageSelection(pageId)
  store.removePage(idx)
  log.addLog(notice('recognize.log.removed', { name: page.inputFileName }))
}

async function onFileUploaded(input: UploadedInputPage): Promise<void> {
  store.addInputPage(input.inputFileName, input.inputFileId, input)
  log.addLog(notice('recognize.log.added', { name: input.inputFileName }))
}

function reuploadForPage(page: TaskPage): void {
  if (reupload.uploading.value) return
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.pdf,.png,.jpg,.jpeg,.tif,.tiff,.musicxml,.xml,.mxl,.txt'
  input.onchange = async () => {
    const file = input.files?.[0]
    if (!file) return
    log.addLog(notice('recognize.log.reuploading', { name: file.name }))
    const result = await reupload.upload(file)
    if (result) {
      const input = uploadedInputPages(result)[0]
      if (!input) return
      const { inputFileId, inputFileName } = input
      const previewable = isPreviewable(inputFileName)
      store.patchPageById(page.id, {
        inputFileId,
        inputFileName,
        sourceDocumentFileId: input.sourceDocumentFileId,
        sourceDocumentName: input.sourceDocumentName,
        sourcePageIndex: input.sourcePageIndex,
        sourceRotation: input.sourceRotation,
        originalFileId: previewable ? inputFileId : '',
        originalFileName: previewable ? inputFileName : '',
        musicxmlFileId: '',
        musicxmlText: '',
        jianpuText: '',
        ocrText: '',
        svgFileId: '',
        status: 'pending',
        errorMessage: [],
      })
      log.addLog(notice('recognize.log.reuploadSuccess', { name: inputFileName }))
    } else {
      message.error(t('recognize.message.reuploadFailed'))
    }
  }
  input.click()
}

async function recognize(): Promise<void> {
  const targets = recognizeTargetPages.value.map((page) => targetFromPage(page, { resetInstrumentProfile: true }))
  if (!targets.length) return
  await submitRecognitionTargets(targets, aiVisionEnabled.value ? 'ai' : 'omr')
}

async function recognizeAllPages(): Promise<void> {
  const targets = store.currentBatchPages
    .filter((page) => isStartablePage(page))
    .map((page) => targetFromPage(page, { resetInstrumentProfile: true }))
  if (!targets.length) return
  await submitRecognitionTargets(targets, aiVisionEnabled.value ? 'ai' : 'omr')
}

function targetFromPage(page: TaskPage, options: { resetInstrumentProfile?: boolean } = {}): RecognitionTarget {
  // Prefer originalFileId for re-recognition if the input temp file was cleaned up
  const fileId = page.originalFileId || page.inputFileId
  const savedProfile = instrumentProfileFromText(page.jianpuText)
  return {
    pageId: page.id,
    inputFileName: page.inputFileName,
    inputFileId: fileId,
    instrumentProfile: options.resetInstrumentProfile
      ? instrumentProfile.value
      : (savedProfile ?? instrumentProfile.value),
  }
}

function instrumentProfileFromText(text: string): InstrumentProfile | null {
  const match = text.match(/^\s*instrument\s*=\s*(general|erhu|ruan|zhongruan|guzheng)\s*$/m)
  if (match?.[1] === 'zhongruan') return 'ruan'
  return (match?.[1] as InstrumentProfile | undefined) ?? null
}

async function submitRecognitionTargets(targets: RecognitionTarget[], mode: RecognitionMode): Promise<void> {
  if (mode === 'ai' && !settings.aiApiKeySet) {
    settings.notifyApiKeyMissing('ai')
    return
  }
  if (mode === 'omr' && settings.enableOmrOcr && !settings.ocrApiKeySet) {
    settings.notifyApiKeyMissing('ocr')
    return
  }
  // Check file existence before starting recognition
  const fileIds = targets.map((t) => t.inputFileId).filter(Boolean)
  if (fileIds.length) {
    try {
      const exists = await requireData(filesApi.existsMany(fileIds))
      const missing = targets.filter((t) => !exists[t.inputFileId])
      if (missing.length) {
        message.error(
          t('recognize.message.fileLost', {
            n: missing.length,
            names: missing.map((tg) => tg.inputFileName).join(', '),
          }),
        )
        for (const tg of missing) {
          store.patchPageById(tg.pageId, {
            status: 'failed',
            errorMessage: [{ key: 'recognize.message.fileLostPatch' }],
          })
        }
        // Only continue with files that still exist
        targets = targets.filter((t) => exists[t.inputFileId])
        if (!targets.length) return
      }
    } catch {
      // If backend is down, failTarget will catch it later
    }
  }

  // Only seal the batch if any target belongs to an unsealed batch (new upload scenario)
  const hasUnsealedPage = targets.some((t) => {
    const page = store.pages.find((p) => p.id === t.pageId)
    return page && !page.batchSealed
  })
  let history: PreparedHistory
  if (recognitionUnmounted) return
  try {
    history = await prepareHistory(targets)
  } catch (error: unknown) {
    const detail = errorNotice(error)
    log.addError(notice('recognize.log.historyCreateFailed', { detail }))
    message.error(t('recognize.message.historyCreateFailed', { detail }))
    return
  }
  if (recognitionUnmounted) return
  if (hasUnsealedPage) store.sealCurrentBatch()
  const historyPageIds = history.pageIds
  await clearBatchRenderPagesForTargets(targets, {
    preserveJianpuText: true,
  })

  // Update existing history pages to 'processing' for re-recognition
  try {
    for (const target of targets) {
      if (recognitionUnmounted) return
      const historyPageId = historyPageIds.get(target.pageId)
      if (!historyPageId) {
        throw new ApiError({ key: 'recognize.error.pageMissingHistory', params: { name: target.inputFileName } })
      }
      registerOwnedLiveRecognitionPage(target.pageId, historyPageId)
      readyOmrPages.delete(target.pageId)
      patchRecognitionPage(target.pageId, {
        historyPageId,
        status: 'processing',
        taskProgressStatus: 'pending',
        progressPercent: 0,
        progressMessage: { key: 'recognize.status.queued' },
        taskId: '',
        ...(isPreviewable(target.inputFileName) ? {
          originalFileId: target.inputFileId,
          originalFileName: target.inputFileName,
        } : {}),
      })
      if (!history.created) {
        await requireData(historyApi.updatePage(historyPageId, {
          status: 'processing',
          task_id: '',
          error_message: [],
        }))
        notifyHistoryPagePatched({
          id: historyPageId,
          patch: {
            status: 'processing',
            error_message: [],
          },
        })
      }
    }
  } catch (error: unknown) {
    for (const target of targets) {
      clearOwnedLiveRecognitionPage(target.pageId)
    }
    const detail = errorNotice(error)
    log.addError(notice('recognize.log.historyStatusFailed', { detail }))
    message.error(t('recognize.message.historyStatusFailed', { detail }))
    return
  }

  if (recognitionUnmounted) return
  const label = mode === 'ai' ? t('recognize.mode.ai') : t('recognize.mode.omr')

  for (const target of targets) {
    const historyPageId = historyPageIds.get(target.pageId) ?? null
    store.beginBackgroundTask()
    const run = mode === 'ai'
      ? runAiTarget(target, historyPageId)
      : runPipelineTarget(target, historyPageId)
    void run.finally(() => {
      store.endBackgroundTask()
    })
  }

  message.success(t('recognize.message.submitted', { n: targets.length, label }))
}

interface PreparedHistory {
  pageIds: Map<string, number>
  created: boolean
}

async function prepareHistory(targets: RecognitionTarget[]): Promise<PreparedHistory> {
  const pageIds = new Map<string, number>()
  // Reuse existing historyPageId for re-recognition
  for (const target of targets) {
    const page = store.pages.find((p) => p.id === target.pageId)
    if (page?.historyPageId) {
      pageIds.set(target.pageId, page.historyPageId)
    }
  }
  if (pageIds.size === targets.length) {
    return { pageIds, created: false }
  }
  if (pageIds.size) {
    throw new ApiError({ key: 'recognize.error.historyIncomplete' })
  }

  const firstTarget = targets[0]
  if (!firstTarget) throw new ApiError({ key: 'recognize.error.noPageToRecognize' })
  const batchPages = batchPagesForPage(firstTarget.pageId)
  if (!batchPages.length) throw new ApiError({ key: 'recognize.error.noSourcePage' })
  const batchId = batchPages[0]?.batchId
  if (
    !batchId
    || targets.some((target) => !batchPages.some((page) => page.id === target.pageId))
    || batchPages.some((page) => page.historyPageId !== null)
  ) {
    throw new ApiError({ key: 'recognize.error.notSameBatch' })
  }

  const selectedPageIds = new Set(targets.map((target) => target.pageId))
  const snapshot = buildHistoryBatchSnapshot(batchPages, selectedPageIds)
  const batchJianpuText = composeJianpuPageText(batchPages)
  const created = await requireData(historyApi.create({
    pages: snapshot.pages,
    jianpu_text: batchJianpuText,
  }))
  if (created.pages.length !== batchPages.length) {
    throw new ApiError({ key: 'recognize.error.historyPageCountMismatch', params: {
      expected: batchPages.length,
      actual: created.pages.length,
    } })
  }

  created.pages.forEach((historyPage, index) => {
    const sourcePage = batchPages[index]
    if (!sourcePage) return
    const selected = selectedPageIds.has(sourcePage.id)
    if (selected && !recognitionUnmounted) registerOwnedLiveRecognitionPage(sourcePage.id, historyPage.id)
    store.patchPageById(sourcePage.id, {
      historyPageId: historyPage.id,
      historyBatchId: created.id,
      ...(created.display_name ? { batchLabel: created.display_name } : {}),
      status: selected ? 'processing' : 'unrecognized',
      errorMessage: [],
    })
    if (selected) pageIds.set(sourcePage.id, historyPage.id)
  })
  store.setBatchJianpuText(batchJianpuText, false, batchId)
  notifyHistoryUpdated()
  return { pageIds, created: true }
}

let recognitionControlTail: Promise<void> = Promise.resolve()
function recognitionControl<T>(action: () => Promise<T>): Promise<T> {
  const result = recognitionControlTail.then(() => {
    if (recognitionUnmounted) throw new ApiError({ key: 'runtime.api.streamCancelled' })
    return action()
  })
  recognitionControlTail = result.then(() => {}, () => {})
  return result
}

function submitRecognitionTask(
  target: RecognitionTarget,
  historyPageId: number | null,
  submit: () => Promise<{ task_id: string }>,
): Promise<{ task_id: string }> {
  return recognitionControl(() => trackLiveRecognitionSubmission(historyPageId, async () => {
    let submitted: { task_id: string }
    try {
      submitted = await submit()
    } catch (error) {
      if (recognitionUnmounted && historyPageId) {
        await failInterruptedSubmission(historyPageId)
      }
      throw error
    }
    ownedTaskIds.add(submitted.task_id)
    await persistRecognitionTaskId(target.pageId, historyPageId, submitted.task_id)
    if (!store.patchPageByHistoryPageId(historyPageId, { taskId: submitted.task_id })) {
      patchRecognitionPage(target.pageId, { taskId: submitted.task_id })
    }
    updateLiveRecognitionPage(target.pageId, { taskId: submitted.task_id })
    return submitted
  }))
}

async function failInterruptedSubmission(historyPageId: number): Promise<void> {
  const detail = { key: 'recognize.error.submitInterrupted' }
  const { data } = await historyApi.updatePage(historyPageId, {
    status: 'failed', task_id: '', error_message: [detail],
  })
  store.patchPageByHistoryPageId(historyPageId, {
    status: 'failed', taskProgressStatus: undefined, errorMessage: [detail], progressMessage: detail,
  })
  if (data) notifyHistoryPagePatched(historyPagePatchFromPage(data))
}

async function runPipelineTarget(target: RecognitionTarget, historyPageId: number | null): Promise<void> {
  markPageProcessing(target, { key: 'recognize.progress.readInput' }, 3)
  let submittedTaskId = ''
  try {
    markPageProcessing(target, { key: 'recognize.progress.submitOmr' }, 8)

    const submitted = await submitRecognitionTask(target, historyPageId, () => {
      if (!target.inputFileId) throw new ApiError({ key: 'recognize.error.noInputFileId' })
      return requireData(pipelineApi.runByFileId({
        file_id: target.inputFileId,
        history_page_id: historyPageId,
        target_key: settings.targetKey,
        accidental_mode: settings.accidentalMode,
        polyphony_mode: settings.polyphonyMode,
        instrument_profile: target.instrumentProfile,
        measure_number_mode: settings.measureNumberMode,
        ...settings.jianpuLayoutRequest,
      }))
    })
    submittedTaskId = submitted.task_id

    if (recognitionUnmounted) return
    const result = await waitForTaskResult(submitted.task_id, target.pageId)
    if (!isPipelineResponse(result)) {
      throw new ApiError({ key: 'recognize.error.omrFormat' })
    }
    await stagePipelineResult(target, submitted.task_id, result)
  } catch (error: unknown) {
    if (recognitionUnmounted) return
    await failTarget(target, historyPageId, error, 'issue.recognitionFailed')
  } finally {
    if (submittedTaskId) ownedTaskIds.delete(submittedTaskId)
  }
}

async function runAiTarget(target: RecognitionTarget, historyPageId: number | null): Promise<void> {
  markPageProcessing(target, { key: 'recognize.mode.ai' }, 5)
  let submittedTaskId = ''
  try {
    const submitted = await submitRecognitionTask(target, historyPageId, () => (
      requireData(aiApi.transcribe({
        file_id: target.inputFileId,
        history_page_id: historyPageId,
        target_key: settings.targetKey,
        accidental_mode: settings.accidentalMode,
        instrument_profile: target.instrumentProfile,
        normalize: true,
      }))
    ))
    submittedTaskId = submitted.task_id

    if (recognitionUnmounted) return
    const response = await waitForTaskResult(submitted.task_id, target.pageId)
    if (!isAiTranscribeResponse(response)) {
      throw new ApiError({ key: 'recognize.error.aiFormat' })
    }
    if (!response.pages.length) throw new ApiError({ key: 'recognize.error.aiNoPage' })

    const warnings = collectAiWarnings(response.pages, response.warnings)
    await applyAiResult(target, response, historyPageId, warnings)
  } catch (error: unknown) {
    if (recognitionUnmounted) return
    await failTarget(target, historyPageId, error, 'issue.aiFailed')
  } finally {
    if (submittedTaskId) ownedTaskIds.delete(submittedTaskId)
  }
}

async function waitForTaskResult(taskId: string, pageId: string): Promise<unknown> {
  const controller = new AbortController()
  recognitionWaitControllers.add(controller)
  let completed: TaskResultResponse
  try {
    completed = await requireData(tasksApi.waitForResult(taskId, (event) => {
      updatePageProgress(pageId, event)
    }, controller.signal))
  } finally {
    recognitionWaitControllers.delete(controller)
  }
  if (!completed.result) {
    throw new ApiError({ key: 'recognize.error.noResult' })
  }
  return completed.result
}

async function persistRecognitionTaskId(
  pageId: string,
  historyPageId: number | null,
  taskId: string,
): Promise<void> {
  if (!historyPageId) return
  try {
    await requireData(historyApi.updatePage(historyPageId, {
      task_id: taskId,
      status: 'processing',
      error_message: [],
    }))
    notifyHistoryPagePatched({
      id: historyPageId,
      patch: {
        task_id: taskId,
        status: 'processing',
        error_message: [],
      },
    })
  } catch (error: unknown) {
    log.addLog(notice('recognize.log.saveTaskIdFailed', { detail: errorNotice(error) }), 'warn')
    updateLiveRecognitionPage(pageId, { taskId })
  }
}

async function resumeInterruptedRecognitionTasks(): Promise<void> {
  let stagedPageId: string | undefined
  for (const page of store.currentBatchPages) {
    const taskId = page.taskId
    if (page.status === 'processing' && !taskId && page.historyPageId
        && !ownedLiveRecognitionPageIds.has(page.id)
        && !isLiveRecognitionSubmitting(page.historyPageId)
        && !Object.keys(liveRecognitionTaskPatch(page.historyPageId, page.status)).length) {
      const historyPageId = page.historyPageId
      void trackLiveRecognitionSubmission(historyPageId, () => failInterruptedSubmission(historyPageId))
      continue
    }
    if (page.status === 'processing' && readyOmrPages.get(page.id)?.taskId === taskId) {
      stagedPageId = page.id
      continue
    }
    if (
      page.status !== 'processing'
      || !taskId
      || ownedTaskIds.has(taskId)
      || resumingTaskIds.has(taskId)
    ) {
      continue
    }
    resumingTaskIds.add(taskId)
    store.beginBackgroundTask()
    void resumeInterruptedRecognitionTask(page, taskId).finally(() => {
      resumingTaskIds.delete(taskId)
      store.endBackgroundTask()
    })
  }
  if (stagedPageId) void finalizeReadyMusicXmlBatch(stagedPageId)
}

async function resumeInterruptedRecognitionTask(page: TaskPage, taskId: string): Promise<void> {
  const target = targetFromPage(page)
  const historyPageId = page.historyPageId
  if (historyPageId) {
    registerOwnedLiveRecognitionPage(page.id, historyPageId)
    updateLiveRecognitionPage(page.id, { taskId })
  }
  try {
    const result = await waitForTaskResult(taskId, page.id)
    if (isPipelineResponse(result)) {
      await stagePipelineResult(target, taskId, result)
      return
    }
    if (isAiTranscribeResponse(result)) {
      if (!result.pages.length) throw new ApiError({ key: 'recognize.error.aiNoPage' })
      const warnings = collectAiWarnings(result.pages, result.warnings)
      await applyAiResult(target, result, historyPageId, warnings)
      return
    }
    throw new ApiError({ key: 'recognize.error.unknownResult' })
  } catch (error: unknown) {
    if (recognitionUnmounted) return
    await failTarget(target, historyPageId, error, 'issue.resumeFailed')
  }
}

function isPipelineResponse(value: unknown): value is PipelineResponse {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return typeof record.musicxml_file_id === 'string'
    && typeof record.jianpu_text === 'string'
}

function isAiTranscribeResponse(value: unknown): value is AiTranscribeResponse {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return typeof record.merged_jianpu_text === 'string' && Array.isArray(record.pages)
}

function patchRecognitionPage(pageId: string, patch: Partial<TaskPage>): void {
  if (store.patchPageById(pageId, patch)) return
  const historyPageId = getLiveRecognitionHistoryPageId(pageId)
  if (historyPageId) {
    store.patchPageByHistoryPageId(historyPageId, patch)
  }
}

function updatePageProgress(pageId: string, event: TaskStatusEvent): void {
  if (event.status === 'completed') return
  const failed = event.status === 'failed'
  const patch: Partial<TaskPage> = {
    taskId: event.task_id,
    status: failed ? 'failed' : 'processing',
    taskProgressStatus: event.status,
    progressPercent: Math.max(0, Math.min(99, Math.round(event.percent))),
    progressMessage: taskProgressText(event),
    errorMessage: failed ? [taskProgressText(event)] : [],
  }
  patchRecognitionPage(pageId, patch)
  updateLiveRecognitionPage(pageId, {
    taskId: event.task_id,
    status: failed ? 'failed' : 'processing',
    taskProgressStatus: event.status,
    progressPercent: patch.progressPercent ?? 0,
    progressMessage: patch.progressMessage ?? null,
    errorMessage: patch.errorMessage ?? [],
  })
  const page = store.pages.find((p) => p.id === pageId)
  const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(pageId)
  if (historyPageId) {
    notifyHistoryPagePatched({
      id: historyPageId,
      patch: {
        status: failed ? 'failed' : 'processing',
        error_message: failed ? [taskProgressText(event)] : [],
      },
    })
  }
}

function markPageProcessing(target: RecognitionTarget, messageText: LocalizedMessage, percent: number, taskProgressStatus = "pending"): void {
  const patch: Partial<TaskPage> = {
    status: 'processing',
    taskProgressStatus,
    progressPercent: percent,
    progressMessage: messageText,
    errorMessage: [],
  }
  patchRecognitionPage(target.pageId, patch)
  updateLiveRecognitionPage(target.pageId, {
    status: 'processing',
    taskProgressStatus,
    progressPercent: percent,
    progressMessage: messageText,
    errorMessage: [],
  })
  const page = store.pages.find((p) => p.id === target.pageId)
  const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(target.pageId)
  if (historyPageId) {
    notifyHistoryPagePatched({
      id: historyPageId,
      patch: { status: 'processing', error_message: [] },
    })
  }
}

async function failTarget(
  target: RecognitionTarget,
  historyPageId: number | null,
  error: unknown,
  prefix: string,
): Promise<void> {
  const msg = errorNotice(error)
  readyOmrPages.delete(target.pageId)
  if (historyPageId !== null) {
    try {
      const updated = await requireData(historyApi.updatePage(historyPageId, {
        task_id: '', status: 'failed', error_message: [msg],
      }))
      notifyHistoryPagePatched(historyPagePatchFromPage(updated))
      notifyHistoryUpdated()
    } catch (error: unknown) {
      log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(error) }), 'warn')
    }
  }
  await clearBatchRenderPagesForPage(target.pageId)
  patchRecognitionPage(target.pageId, {
    taskId: '', status: 'failed', progressPercent: 100,
    progressMessage: msg, errorMessage: [msg],
  })
  clearOwnedLiveRecognitionPage(target.pageId)
  void finalizeReadyMusicXmlBatch(target.pageId)
  const item = notice(prefix, { name: target.inputFileName, reason: msg })
  log.addError(item)
  message.error(present(item))
}

async function persistPageResult(
  target: RecognitionTarget,
  result: PageResult,
  historyPageId: number | null,
): Promise<HistoryPage | null> {
  try {
    if (historyPageId) {
      const updated = await requireData(historyApi.updatePage(historyPageId, {
        task_id: '',
        musicxml_file_id: result.musicxml_file_id,
        jianpu_text: result.jianpu_text,
        ocr_text: result.ocr_text,
        svg_file_id: result.svg_file_id,
        overlay_svg_file_id: result.overlay_svg_file_id,
        overlay_file_id: result.overlay_file_id ?? '',
        source_map_file_id: result.source_map_file_id ?? '',
        text_hash: result.text_hash ?? '',
        text_anchors: result.text_anchors ?? [],
        text_anchor_baseline_text: result.text_anchor_baseline_text,
        text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
        text_attachments: result.text_attachments,
        status: result.status,
        error_message: result.error_message,
        omr_file_id: result.omr_file_id ?? '',
        original_musicxml: result.musicxml_text ?? '',
        working_musicxml: result.musicxml_text ?? '',
        deleted_source_ids: [],
        recognition_candidate_selections: {},
      }))
      syncStoreFromHistoryPage(target.pageId, updated)
      notifyHistoryPagePatched(historyPagePatchFromPage(updated))
      return updated
    } else {
      const created = await requireData(historyApi.create({
        pages: [{
          input_file_name: result.input_file_name,
          input_file_id: result.input_file_id,
          task_id: '',
          musicxml_file_id: result.musicxml_file_id,
          jianpu_text: result.jianpu_text,
          ocr_text: result.ocr_text,
          svg_file_id: result.svg_file_id,
          overlay_svg_file_id: result.overlay_svg_file_id,
          overlay_file_id: result.overlay_file_id ?? '',
          source_map_file_id: result.source_map_file_id ?? '',
          text_hash: result.text_hash ?? '',
          text_anchors: result.text_anchors ?? [],
          text_anchor_baseline_text: result.text_anchor_baseline_text,
          text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
          text_attachments: result.text_attachments ?? [],
          status: result.status,
          error_message: result.error_message,
          omr_file_id: result.omr_file_id ?? '',
          original_musicxml: result.musicxml_text ?? '',
          working_musicxml: result.musicxml_text ?? '',
          deleted_source_ids: [],
        }],
      }))
      const pageId = created.pages[0]?.id
      if (pageId) {
        store.patchPageById(target.pageId, {
          historyPageId: pageId,
          historyBatchId: created.id,
          ...(created.display_name ? { batchLabel: created.display_name } : {}),
        })
      }
      const createdPage = created.pages[0]
      if (createdPage) {
        syncStoreFromHistoryPage(target.pageId, createdPage)
        notifyHistoryPagePatched(historyPagePatchFromPage(createdPage))
      }
      notifyHistoryUpdated()
      return createdPage ?? null
    }
  } catch (error: unknown) {
    log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(error) }), 'warn')
    return null
  }
}

function syncStoreFromHistoryPage(pageId: string, page: HistoryPage): void {
  const existing = store.pages.find((entry) => entry.id === pageId)
    ?? store.pages.find((entry) => entry.historyPageId === page.id)
  const hasTextAnchorBaseline = page.text_anchor_baseline_text !== undefined
    && page.text_anchor_baseline_anchors !== undefined
  const patch = {
    historyPageId: page.id,
    taskId: page.task_id || '',
    musicxmlFileId: page.musicxml_file_id,
    jianpuText: page.jianpu_text,
    ocrText: page.ocr_text,
    svgFileId: page.svg_file_id,
    overlayFileId: page.overlay_file_id || page.overlay_svg_file_id || '',
    sourceMapFileId: page.source_map_file_id ?? '',
    textHash: page.text_hash ?? '',
    textAnchors: page.text_anchors ?? [],
    textAnchorBaselineText: hasTextAnchorBaseline
      ? page.text_anchor_baseline_text
      : page.jianpu_text,
    textAnchorBaselineAnchors: hasTextAnchorBaseline
      ? page.text_anchor_baseline_anchors
      : (page.text_anchors ?? []),
    textAttachments: page.text_attachments ?? [],
    svgFileIds: existing?.svgFileId === page.svg_file_id && existing.svgFileIds.length
      ? existing.svgFileIds : (page.svg_file_id ? [page.svg_file_id] : []),
    historyBatchId: page.batch_id ?? null,
    status: page.status as TaskPageStatus,
    progressPercent: page.status === 'processing' ? 99 : 100,
    progressMessage: page.status === 'completed'
      ? { key: 'recognize.progress.done' }
      : page.status === 'transcription_pending'
        ? { key: 'recognize.transcription.pagePending' }
        : page.error_message[0] ?? { key: 'recognize.progress.rerendering' },
    errorMessage: page.error_message,
    omrFileId: page.omr_file_id ?? '',
    originalMusicxml: page.original_musicxml ?? '',
    workingMusicxml: page.working_musicxml ?? '',
    deletedSourceIds: page.deleted_source_ids ?? [],
    recognitionCandidateSelections: page.recognition_candidate_selections ?? {},
    ...liveRecognitionTaskPatch(page.id, page.status),
  }
  if (!store.patchPageById(pageId, patch)) {
    store.patchPageByHistoryPageId(page.id, patch)
  }
}

async function stagePipelineResult(
  target: RecognitionTarget,
  taskId: string,
  result: PipelineResponse,
): Promise<void> {
  const page = store.pages.find((entry) => entry.id === target.pageId)
  if (page?.taskId !== taskId || recognitionUnmounted) return
  readyOmrPages.set(page.id, { taskId, result })
  markPageProcessing(target, { key: 'recognize.progress.finalizingBatch' }, 99, 'completed')
  await finalizeReadyMusicXmlBatch(page.id)
}

async function finalizeReadyMusicXmlBatch(pageId: string, retry = false): Promise<void> {
  const batchId = batchPagesForPage(pageId)[0]?.batchId
  if (!batchId || recognitionUnmounted) return
  const inFlight = omrFinalizationInFlight.get(batchId)
  if (inFlight) return inFlight
  const finalize = (async () => {
    try {
      // If the editor changes during conversion, take another current snapshot.
      for (let attempt = 0; attempt < 2; attempt += 1) {
        if (await finalizeMusicXmlSnapshot(pageId, batchId, retry)) return
      }
      if (!recognitionUnmounted) throw new ApiError({ key: 'recognize.error.batchChanged' })
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      const detail = errorNotice(error)
      log.addLog(notice('recognize.log.finalizeBatchFailed', { detail }), 'warn')
      if (error instanceof ApiError && error.code === 'history_write_conflict') {
        message.warning(t('recognize.error.batchChanged'))
        return
      }
      try {
        const saved = await saveUntranscribedPages(pageId, batchId, detail)
        if (saved) {
          message.warning(t('recognize.transcription.savedForRetry', { n: saved }))
          return
        }
      } catch (saveError: unknown) {
        log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(saveError) }), 'warn')
      }
      for (const page of batchPagesForPage(pageId)) {
        const task = readyOmrPages.get(page.id)
        if (task) void recognitionApi.phase(task.taskId, 'failed')
      }
      message.error(t('recognize.log.finalizeBatchFailed', { detail }))
    }
  })()
  omrFinalizationInFlight.set(batchId, finalize)
  try {
    await finalize
  } finally {
    if (omrFinalizationInFlight.get(batchId) === finalize) {
      omrFinalizationInFlight.delete(batchId)
    }
  }
}

async function saveUntranscribedPages(pageId: string, batchId: string, detail: LocalizedMessage): Promise<number> {
  const candidates = batchPagesForPage(pageId)
  const historyBatchId = historyBatchIdForPages(candidates)
  if (candidates[0]?.batchId !== batchId || historyBatchId === null) return 0
  const readyById = new Map(candidates.flatMap((page) => {
    const ready = readyOmrPages.get(page.id)
    return page.historyPageId !== null && ready && ready.taskId === page.taskId
      ? [[page.historyPageId, { page, ready }] as const] : []
  }))
  if (!readyById.size) return 0

  let originalVersions: Map<number, string | null | undefined> | undefined
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const persisted = await requireData(historyApi.get(historyBatchId))
    const versions = (originalVersions ??= new Map(
      persisted.pages.map((page) => [page.id, page.working_musicxml_sha256]),
    ))
    const accepted = new Set<number>()
    const pages: HistoryBatchSaveRequest['pages'] = persisted.pages.map((page) => {
      const entry = readyById.get(page.id)
      const stored = {
        ...page,
        page_id: page.id,
        text_attachments: page.text_attachments ?? [],
        overlay_file_id: page.overlay_file_id || page.overlay_svg_file_id || '',
        source_map_file_id: page.source_map_file_id ?? '',
        text_hash: page.text_hash ?? '',
        text_anchors: page.text_anchors ?? [],
        omr_file_id: page.omr_file_id ?? '',
        deleted_source_ids: page.deleted_source_ids ?? [],
      }
      if (!entry || page.task_id !== entry.ready.taskId || page.input_file_id !== entry.page.inputFileId
          || page.source_rotation !== entry.page.sourceRotation
          || versions.get(page.id) !== page.working_musicxml_sha256
          || (entry.page.workingMusicxml && entry.page.workingMusicxml !== page.working_musicxml)) return stored
      const result = entry.ready.result
      const split = splitJianpuAndOcr(result.jianpu_text)
      accepted.add(page.id)
      return {
        ...stored,
        task_id: '',
        status: 'transcription_pending',
        error_message: distinctMessages([detail, ...(result.warnings ?? [])]),
        musicxml_file_id: result.musicxml_file_id,
        notation_options: result.notation_options,
        original_musicxml: result.musicxml_text ?? '',
        working_musicxml: result.musicxml_text ?? '',
        jianpu_text: split.jianpuText,
        text_hash: result.text_hash ?? '',
        text_anchors: result.text_anchors ?? [],
        text_anchor_baseline_text: split.jianpuText,
        text_anchor_baseline_anchors: result.text_anchors ?? [],
        text_attachments: result.text_attachments ?? [],
        ocr_text: returnedPipelineOcrText(result) || split.ocrText,
        svg_file_id: result.svg_file_id,
        overlay_file_id: result.overlay_file_id || result.overlay_svg_file_id || '',
        source_map_file_id: result.source_map_file_id ?? '',
        omr_file_id: result.omr_file_id ?? '',
        deleted_source_ids: [],
        recognition_candidate_selections: {},
      }
    })
    if (!accepted.size) return 0
    const response = await historyApi.saveBatch(historyBatchId, {
      source: 'auto',
      expected: musicXmlBatchExpectation(persisted),
      jianpu_text: persisted.jianpu_text ?? '',
      pages,
      render_page_file_ids: [],
      render_page_ocr_texts: persisted.render_page_ocr_texts ?? [],
      render_output_stale: true,
      render_layout_key: '',
      render_layout_override: persisted.render_layout_override,
    })
    if (response.error?.code === 'history_write_conflict' && attempt === 0) continue
    if (response.error) throw response.error
    const saved = response.data
    if (recognitionUnmounted) return accepted.size
    for (const page of saved.pages) {
      if (!accepted.has(page.id)) continue
      const { page: original, ready } = readyById.get(page.id)!
      const local = store.pages.find((candidate) => candidate.id === original.id)
      if (local?.taskId === ready.taskId && local.sourceRotation === original.sourceRotation
          && local.workingMusicxml === original.workingMusicxml) {
        syncStoreFromHistoryPage(original.id, page)
        if (readyOmrPages.get(original.id) === ready) readyOmrPages.delete(original.id)
        clearOwnedLiveRecognitionPage(original.id)
      }
      notifyHistoryPagePatched(historyPagePatchFromPage(page))
    }
    store.setBatchRenderPageFileIds([], batchId)
    notifyHistoryUpdated()
    return accepted.size
  }
  return 0
}

async function retryBatchTranscription(): Promise<void> {
  if (store.isBusy || store.backgroundTaskCount > 0) return
  const page = store.currentBatchPages.find((entry) => entry.status === 'transcription_pending')
  if (!page) return
  store.beginBackgroundTask()
  try {
    await finalizeReadyMusicXmlBatch(page.id, true)
  } finally {
    store.endBackgroundTask()
  }
}

async function finalizeMusicXmlSnapshot(pageId: string, batchId: string, retry: boolean): Promise<boolean> {
  const pages = batchPagesForPage(pageId)
  const hasRetryPages = pages.some((page) => page.status === 'transcription_pending')
  const canRetry = retry && hasRetryPages && pages.every((page) => page.status !== 'processing' && page.status !== 'pending')
  const ready = readyMusicXmlBatch(pages, readyOmrPages) ?? (canRetry ? new Map<string, ReadyMusicXmlPage>() : null)
  if (!ready || recognitionUnmounted) return true
  const historyBatchId = historyBatchIdForPages(pages)
  if (historyBatchId === null) return true
  const batchText = store.batchJianpuTextFor(batchId)
  const revision = JSON.stringify(store.captureBatchChangeRevision(batchId))
  const isCurrent = () => !recognitionUnmounted
    && store.batchJianpuTextFor(batchId) === batchText
    && JSON.stringify(store.captureBatchChangeRevision(batchId)) === revision
    && sameMusicXmlBatchSources(pages, batchPagesForPage(pageId))
  const persisted = await requireData(historyApi.get(historyBatchId))
  if (!isCurrent()) return false
  if (persisted.pages.length !== pages.length || persisted.pages.some(
    (page, index) => page.id !== pages[index]?.historyPageId || page.task_id !== pages[index]?.taskId,
  )) {
    throw new ApiError({ key: 'recognize.error.batchChanged' })
  }
  const sourceChanged = persisted.pages.some((savedPage, index) => {
    const local = pages[index]!
    return local.musicxmlFileId !== (savedPage.musicxml_file_id ?? '')
      || (!!local.workingMusicxml && local.workingMusicxml !== savedPage.working_musicxml)
  })
  if (sourceChanged) {
    throw new ApiError({ key: 'recognize.error.batchChanged' }, 'validation', undefined, 'history_write_conflict')
  }

  const keepDraft = store.isBatchJianpuDirty(batchId)
  const savedText = hasRetryPages || persisted.pending_jianpu_page_ids?.length
    ? persisted.jianpu_text ?? '' : restoreJianpuPageText(persisted.jianpu_text ?? '', pages)
  if (!keepDraft && savedText !== batchText) throw new ApiError({ key: 'recognize.error.batchChanged' })
  const hydrated = pages.map((page, index) => ({
    ...page,
    originalMusicxml: persisted.pages[index]?.original_musicxml ?? page.originalMusicxml,
    workingMusicxml: persisted.pages[index]?.working_musicxml ?? '',
  }))
  const savedOptions = new Map(hydrated.map((page, index) => [page.id, persisted.pages[index]?.notation_options]))
  const pending = new Set(store.batchJianpuPendingPageIdsFor(batchId))
  const savedPending = new Set(persisted.pending_jianpu_page_ids ?? [])
  for (const page of hydrated) {
    if (page.historyPageId !== null && savedPending.has(page.historyPageId)) pending.add(page.id)
  }
  const { inputs, activeBodies, retainedIds } = planMusicXmlBatch(hydrated, batchText, ready, savedOptions, pending)
  const taskIds = [...ready.values()].map(page => page.taskId)
  for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'transcribing'))
  const firstScoreIndex = inputs.findIndex((page) => page.kind !== 'gap')
  const options = ready.values().next().value?.result.notation_options ?? {
    target_key: settings.targetKey,
    accidental_mode: settings.accidentalMode,
    polyphony_mode: settings.polyphonyMode,
  }
  const converted = await requireData(convertApi.musicxmlBatchToJianpu({
    ...options,
    pages: inputs,
  }))
  if (!isCurrent()) return false

  const convertedById = new Map(converted.pages.map((page) => [page.page_id, page]))
  if (convertedById.size !== inputs.filter((page) => page.kind === 'musicxml').length
      || inputs.some((page) => page.kind === 'musicxml' && !convertedById.has(page.page_id))) {
    throw new ApiError({ key: 'recognize.error.omrFormat' })
  }
  const nextPages = await Promise.all(hydrated.map(async (page, index) => {
    const doc = convertedById.get(page.id)
    if (!doc) return page
    const result = ready.get(page.id)?.result
    const text = ensureRecognizedPageTempoHeader(doc.jianpu_text, index === firstScoreIndex ? 0 : 1)
    const sourceAnchors = doc.text_anchors ?? []
    const alignment = reconcileTextAnchors(doc.jianpu_text, text, sourceAnchors)
    const anchors = alignment.reconciled
      ? alignment.anchors
      : sourceAnchors.map((anchor) => ({ ...anchor, valid: false }))
    const textHash = text === doc.jianpu_text && doc.text_hash ? doc.text_hash : await hashJianpuText(text)
    const warnings = distinctMessages([...(result?.warnings ?? []), ...(doc.warnings ?? [])])
    const preservePreview = !keepDraft && !retainedIds.has(page.id) && index === firstScoreIndex && (result
      ? splitJianpuAndOcr(result.jianpu_text).jianpuText.trim() === doc.jianpu_text.trim()
      : page.jianpuText === text && page.textHash === textHash)
    const svgFileIds = preservePreview
      ? (result ? renderPageIds(result.render_pages, result.svg_file_id) : page.svgFileIds)
      : []
    if (keepDraft || retainedIds.has(page.id)) {
      pending.add(page.id)
    } else {
      activeBodies[index] = text
    }
    return {
      ...page,
      ...(result ? {
        musicxmlFileId: result.musicxml_file_id,
        musicxmlText: '',
        originalMusicxml: result.musicxml_text ?? '',
        workingMusicxml: result.musicxml_text ?? '',
        overlayFileId: result.overlay_file_id || result.overlay_svg_file_id || '',
        sourceMapFileId: result.source_map_file_id ?? '',
        omrFileId: result.omr_file_id ?? '',
        deletedSourceIds: [],
        recognitionCandidateSelections: {},
        textAttachments: result.text_attachments ?? [],
        ocrText: returnedPipelineOcrText(result) || splitJianpuAndOcr(result.jianpu_text).ocrText,
        originalFileName: isPreviewable(page.inputFileName) ? page.inputFileName : '',
        originalFileId: isPreviewable(page.inputFileName) ? page.inputFileId : '',
      } : {}),
      ...(result || page.status === 'transcription_pending' ? {
        taskId: '',
        status: 'completed' as const,
        progressPercent: 100,
        progressMessage: { key: 'recognize.progress.done' },
      } : {}),
      jianpuText: text,
      jianpuDirty: false,
      textHash,
      textAnchors: anchors,
      textAnchorBaselineText: text,
      textAnchorBaselineAnchors: anchors,
      svgFileId: svgFileIds[0] ?? '',
      svgFileIds,
      errorMessage: warnings.length ? warnings
        : (result || page.status === 'transcription_pending' ? [] : page.errorMessage),
    }
  }))
  if (!isCurrent()) return false

  const nextText = keepDraft ? persisted.jianpu_text ?? '' : composeJianpuPageText(
    nextPages.map((page, index) => ({ ...page, jianpuText: activeBodies[index] })),
  )
  const snapshot = buildBatchPersistenceSnapshot({
    pages: nextPages,
    jianpuText: nextText,
    renderPageFileIds: [],
    renderPageOcrTexts: store.batchRenderPageOcrTextsFor(batchId),
    renderOutputStale: true,
    renderLayoutKey: '',
    renderLayoutOverride: store.batchLayoutOverrideFor(batchId),
    source: 'auto',
    pendingPageIds: pending,
    notationOptions: new Map(inputs.filter((page) => page.kind === 'musicxml')
      .map((page) => [page.page_id, page.options ?? options])),
  })
  if (snapshot.kind !== 'update') return true
  for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'saving'))
  if (!isCurrent()) return false
  const saved = await requireData(historyApi.saveBatch(historyBatchId, {
    ...snapshot.request,
    expected: musicXmlBatchExpectation(persisted),
  }))
  const draftChanged = !isCurrent()
  if (recognitionUnmounted) return true
  for (const page of nextPages) {
    if (!convertedById.has(page.id)) continue
    const current = store.pages.find((entry) => entry.id === page.id)
    const previous = pages.find((entry) => entry.id === page.id)
    if (current?.taskId !== previous?.taskId || current?.sourceRotation !== previous?.sourceRotation
        || current?.workingMusicxml !== previous?.workingMusicxml || current?.musicxmlFileId !== previous?.musicxmlFileId) continue
    store.patchPageById(page.id, page)
    readyOmrPages.delete(page.id)
    clearOwnedLiveRecognitionPage(page.id)
    if (draftChanged) pending.add(page.id)
    const savedPage = saved.pages.find((entry) => entry.id === page.historyPageId)
    if (savedPage) notifyHistoryPagePatched(historyPagePatchFromPage(savedPage))
    for (const warning of page.errorMessage) log.addLog(warning, 'warn')
    if (ready.has(page.id)) log.addLog(notice('recognize.log.recognizeDone', { name: page.inputFileName }))
  }
  if (!keepDraft && !draftChanged) store.setBatchJianpuText(nextText, false, batchId)
  for (const id of pending) store.markBatchJianpuPagePending(id, batchId)
  store.setBatchRenderPageFileIds([], batchId)
  notifyHistoryUpdated()
  void maybeRenderCompletedBatchForPage(pageId, saved)
  return true
}

async function applyAiResult(
  target: RecognitionTarget,
  response: AiTranscribeResponse,
  historyPageId: number | null,
  warnings: LocalizedMessage[],
): Promise<void> {
    const taskId = store.pages.find(page => page.id === target.pageId)?.taskId
    const batchPageIndex = batchPagesForPage(target.pageId)
      .findIndex((page) => page.id === target.pageId)
    const mergedJianpuText = ensureRecognizedPageTempoHeader(
      response.merged_jianpu_text,
      batchPageIndex,
    )
    let svgFileId = ''
    let svgFileIds: string[] = []
    patchRecognitionPage(target.pageId, {
      inputFileName: target.inputFileName,
      inputFileId: target.inputFileId,
      originalFileName: target.inputFileName,
      originalFileId: target.inputFileId,
      musicxmlFileId: '',
      musicxmlText: '',
      jianpuText: mergedJianpuText,
      textAnchors: [],
      textAnchorBaselineText: mergedJianpuText,
      textAnchorBaselineAnchors: [],
      ocrText: '',
      jianpuDirty: false,
      svgFileId,
      svgFileIds,
      taskId: '',
      status: 'completed',
      progressPercent: 100,
      progressMessage: { key: 'recognize.progress.aiDone' },
      errorMessage: warnings,
    })
    const pageResult: PageResult = {
      input_file_name: target.inputFileName,
      input_file_id: target.inputFileId,
      musicxml_file_id: '',
      jianpu_text: mergedJianpuText,
      ocr_text: '',
      svg_file_id: svgFileId,
      overlay_svg_file_id: '',
      text_anchors: [],
      text_anchor_baseline_text: mergedJianpuText,
      text_anchor_baseline_anchors: [],
      status: 'completed',
      error_message: warnings,
    }
    if (taskId) await recognitionApi.phase(taskId, 'saving')
    const savedPage = await persistPageResult(target, pageResult, historyPageId)
    await syncBatchJianpuTextForPage(target.pageId)
    if (taskId && !savedPage) await recognitionApi.phase(taskId, 'failed')
    if (savedPage) notifyHistoryUpdated()
    void finalizeReadyMusicXmlBatch(target.pageId)
    void maybeRenderCompletedBatchForPage(target.pageId)
    clearOwnedLiveRecognitionPage(target.pageId)
    if (warnings.length) {
      log.addLog(notice('recognize.log.aiDone', { name: target.inputFileName }))
      for (const warning of warnings) log.addLog(warning, 'warn')
      message.warning(warnings.slice(0, 3).map(present).join(' · '))
    } else {
      log.addLog(notice('recognize.log.aiDone', { name: target.inputFileName }))
      message.success(t('recognize.message.aiDone', { name: target.inputFileName }))
    }
  }

function collectAiWarnings(pages: AiTranscribedPage[], responseWarnings: LocalizedMessage[] | undefined): LocalizedMessage[] {
  return distinctMessages([
    ...(responseWarnings ?? []),
    ...pages.flatMap((page) => [...(page.validation_errors ?? []), ...(page.warnings ?? [])]),
  ])
}

function taskProgressText(event: TaskStatusEvent): LocalizedMessage {
  if (event.status === 'pending') return { key: 'recognize.status.queued' }
  if (event.status === 'failed') return event.error ?? event.message ?? { key: 'recognize.progress.taskFailed' }
  return event.message ?? { key: 'recognize.progress.processing' }
}

function renderPageIds(pages: PipelineResponse['render_pages'], fallback: string): string[] {
  const ids = (pages ?? []).map((page) => page.svg_file_id).filter(Boolean)
  return ids.length ? ids : (fallback ? [fallback] : [])
}

function publicationInputRevision(batchId: string): string {
  return JSON.stringify([
    store.batchJianpuTextFor(batchId),
    store.captureBatchChangeRevision(batchId),
    store.batchJianpuPendingPageIdsFor(batchId),
    store.pages.filter((page) => page.batchId === batchId).map((page) => [
      page.id, page.historyPageId, page.status, page.taskId, page.inputFileId,
      page.sourceRotation, page.musicxmlFileId, page.jianpuText, page.textHash, page.ocrText,
    ]),
    resolveJianpuLayoutConfig(settings.jianpuLayoutRequest, store.batchLayoutOverrideFor(batchId)),
    settings.targetKey, settings.accidentalMode, settings.measureNumberMode, instrumentProfile.value,
  ])
}

async function maybeRenderCompletedBatchForPage(pageId: string, savedBatch?: HistoryBatch): Promise<void> {
  const batchPages = batchPagesForPage(pageId)
  const batchId = batchPages[0]?.batchId
  if (!batchId || !isRecognitionBatchReadyForRender(batchPages.map((page) => page.status))) return

  const currentRender = batchRenderInFlight.get(batchId)
  if (currentRender) return currentRender

  const controller = new AbortController()
  recognitionWaitControllers.add(controller)
  const render = (async () => {
    let revision: string | undefined
    const isCurrent = () => !recognitionUnmounted && !controller.signal.aborted
      && revision === publicationInputRevision(batchId)
    const record = (status: PublicationStatus) => {
      if (revision !== undefined && isCurrent()) publicationStatuses.set(batchId, { revision, status })
    }
    try {
      if (!savedBatch) await syncBatchJianpuTextForPage(pageId)
      if (recognitionUnmounted) return
      const currentPages = batchPagesForPage(pageId)
      if (currentPages[0]?.batchId !== batchId
          || !isRecognitionBatchReadyForRender(currentPages.map((page) => page.status))
          || store.batchJianpuPendingPageIdsFor(batchId).length) return

      const batchText = store.batchJianpuTextFor(batchId)
      const sourcePages = buildBatchRenderRequests(currentPages, {
        jianpuText: batchText,
        fallbackTitle: t('recognize.render.jianpuTitle'),
      })
      if (!sourcePages.length) return
      const pages = sourcePages.map((page, index) => ({
        ...page,
        text_anchors: currentPages[index]?.textAnchors ?? [],
      }))
      const layoutOverride = store.batchLayoutOverrideFor(batchId)
      const layoutConfig = resolveJianpuLayoutConfig(settings.jianpuLayoutRequest, layoutOverride)
      const historyBatchId = historyBatchIdForPages(currentPages)
      revision = publicationInputRevision(batchId)
      record({ phase: 'checking' })
      const saved = savedBatch ?? (historyBatchId
        ? await requireData(historyApi.get(historyBatchId, false))
        : null)
      if (!isCurrent()) return
      if (saved) {
        const savedText = saved.jianpu_text ?? ''
        if (!saved.render_state_revision || saved.pending_jianpu_page_ids?.length
            || (savedText !== batchText && restoreJianpuPageText(savedText, currentPages) !== batchText)
            || saved.pages.length !== currentPages.length
            || saved.pages.some((page, index) => {
              const local = currentPages[index]
              return local?.historyPageId !== page.id || local.taskId !== page.task_id
                || local.musicxmlFileId !== page.musicxml_file_id || local.textHash !== (page.text_hash ?? '')
            })) return
      }

      const validation = await requireData(
        syntaxApi.validate({ jianpu_text: batchText, purpose: 'publication' }, controller.signal),
      )
      if (!isCurrent()) return
      const errors = validation.diagnostics.filter((entry) => entry.severity === 'error')
      const firstError = errors[0]
      if (firstError) {
        const status = { phase: 'blocked' as const, errorCount: errors.length, firstError }
        record(status)
        log.addLog(publicationStatusText(status), 'warn')
        return
      }

      const result = await requireData(renderApi.batchA4({
        pages,
        source_pages: sourcePages,
        strict_syntax: true,
        render_page_ocr_texts: batchRenderPageOcrTextsForRequest(batchId),
        target_key: settings.targetKey,
        accidental_mode: settings.accidentalMode,
        instrument_profile: currentPages
          .map((page) => instrumentProfileFromText(page.jianpuText))
          .find((profile): profile is InstrumentProfile => profile !== null)
          ?? instrumentProfile.value,
        measure_number_mode: settings.measureNumberMode,
        initial_measure_number: 1,
        ...layoutConfig,
      }, controller.signal))
      if (!isCurrent()) return
      const ids = result.pages.map((page) => page.svg_file_id).filter(Boolean)
      if (!ids.length) throw new ApiError({ key: 'recognize.publication.empty' })
      const layoutKey = result.pages[0]?.layout_key || jianpuLayoutConfigKey(layoutConfig)
      const ocrTexts = renderResponsePageOcrTexts(result.pages)
      if (historyBatchId !== null && saved) {
        await requireData(historyApi.updateRenderState(historyBatchId, {
          render_page_file_ids: ids,
          render_page_ocr_texts: ocrTexts,
          render_output_stale: false,
          render_layout_key: layoutKey,
          render_layout_override: layoutOverride,
          expected_render_state_revision: saved.render_state_revision,
        }))
        notifyHistoryUpdated()
      }
      if (!isCurrent()) return
      store.setBatchRenderPageFileIds(ids, batchId, layoutKey)
      store.setBatchRenderPageOcrTexts(ocrTexts, false, batchId)
      store.markBatchRenderPageOcrClean(batchId)
      const status = {
        phase: 'done' as const,
        warningCount: validation.diagnostics.filter((entry) => entry.severity === 'warning').length,
      }
      record(status)
      log.addLog(publicationStatusText(status), status.warningCount ? 'warn' : 'info')
    } catch (error: unknown) {
      if (isRenderAborted(error) || recognitionUnmounted || (revision !== undefined && !isCurrent())) return
      const status = { phase: 'failed' as const, detail: errorNotice(error) }
      record(status)
      log.addLog(publicationStatusText(status), 'warn')
    } finally {
      const state = publicationStatuses.get(batchId)
      if (state?.revision === revision && state?.status.phase === 'checking') {
        publicationStatuses.delete(batchId)
      }
    }
  })()
  batchRenderInFlight.set(batchId, render)
  try {
    await render
  } finally {
    recognitionWaitControllers.delete(controller)
    if (batchRenderInFlight.get(batchId) === render) {
      batchRenderInFlight.delete(batchId)
    }
  }
}

async function clearBatchRenderPagesForTargets(
  targets: RecognitionTarget[],
  options: { preserveJianpuText?: boolean } = {},
): Promise<void> {
  const batchIds = new Set<string>()
  for (const target of targets) {
    const page = store.pages.find((entry) => entry.id === target.pageId)
    if (page?.batchId) batchIds.add(page.batchId)
  }
  for (const batchId of batchIds) {
    if (!options.preserveJianpuText && !store.isBatchJianpuDirty(batchId)) {
      store.setBatchJianpuText('', false, batchId)
    }
    await clearBatchRenderPages(batchId)
  }
}

async function clearBatchRenderPagesForPage(pageId: string): Promise<void> {
  const page = store.pages.find((entry) => entry.id === pageId)
  if (!page?.batchId) return
  await clearBatchRenderPages(page.batchId)
}

async function clearBatchRenderPages(batchId: string): Promise<void> {
  store.setBatchRenderPageFileIds([], batchId)
  const historyBatchId = historyBatchIdForPages(store.pages.filter((page) => page.batchId === batchId))
  if (!historyBatchId) return
  try {
    await requireData(historyApi.updateRenderState(historyBatchId, {
      render_page_file_ids: [],
      render_page_ocr_texts: store.batchRenderPageOcrTextsFor(batchId),
      render_output_stale: true,
      render_layout_key: '',
      render_layout_override: store.batchLayoutOverrideFor(batchId),
    }))
    notifyHistoryUpdated()
  } catch (error: unknown) {
    log.addLog(notice('recognize.log.clearRenderFailed', { detail: errorNotice(error) }), 'warn')
  }
}

function batchPagesForPage(pageId: string): TaskPage[] {
  return recognitionBatchPagesForPage(
    store.pages,
    pageId,
    getLiveRecognitionHistoryPageId(pageId),
  )
}

function batchRenderPageOcrTextsForRequest(batchId: string | undefined) {
  if (!batchId) return []
  const entries = store.batchRenderPageOcrTextsFor(batchId)
  if (store.isBatchRenderPageOcrDirty(batchId)) return entries
  return entries.filter((item) => item.ocr_text.trim())
}

function returnedPipelineOcrText(result: PipelineResponse): string {
  return result.ocr_text || result.render_pages?.find((page) => page.ocr_text)?.ocr_text || ''
}

async function syncBatchJianpuTextForPage(pageId: string): Promise<void> {
  const batchPages = batchPagesForPage(pageId)
  const batchId = batchPages[0]?.batchId
  if (!batchId) return
  if (store.isBatchJianpuDirty(batchId) || store.batchJianpuPendingPageIdsFor(batchId).length) {
    store.markBatchJianpuPagePending(pageId, batchId)
    return
  }
  const text = ensureRecognizedTempoHeader(composeJianpuPageText(batchPages))
  store.setBatchJianpuText(text, false, batchId)
  const historyBatchId = historyBatchIdForPages(batchPages)
  if (!historyBatchId) return
  try {
    await requireData(historyApi.updateBatchJianpuText(historyBatchId, { jianpu_text: text, source: 'auto' }))
  } catch (error: unknown) {
    log.addLog(notice('recognize.log.saveBatchJianpuFailed', { detail: errorNotice(error) }), 'warn')
  }
}

function historyBatchIdForPages(batchPages: TaskPage[]): number | null {
  return batchPages.find((page) => page.historyBatchId != null)?.historyBatchId ?? null
}

defineExpose({ retryBatchTranscription })
</script>

<style scoped>
.recognize-view {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
}

.rv-header {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 12px;
  min-height: 46px;
  padding: 4px 16px;
  background: var(--bg-elevated);
  border-bottom: 1px solid var(--border);
}

.rv-title {
  display: flex;
  align-items: center;
}

.rv-header h2 {
  font-size: 20px;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
}

.rv-header p {
  font-size: 13px;
  color: var(--text-tertiary);
  margin: 4px 0 0;
}

.rv-header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

/* 官网链接(右上) */
.rv-website {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 16px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1;
  font-weight: 500;
  cursor: pointer;
  transition: color 0.18s ease, border-color 0.18s ease, background 0.18s ease;
}
.rv-website:hover,
.rv-website.active {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-light);
}
.rv-website:active {
  transform: translateY(1px);
}

/* 官方Q群气泡卡片(自按钮向下弹出) */
.rv-qq { position: relative; }
.rv-qq-card {
  position: absolute;
  top: calc(100% + 10px);
  right: 0;
  width: 212px;
  padding: 14px 14px 16px;
  border-radius: 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.28), 0 4px 12px rgba(0, 0, 0, 0.08);
  text-align: center;
  z-index: 60;
}
/* 指向按钮的小箭头 */
.rv-qq-card::after {
  content: '';
  position: absolute;
  top: -6px;
  right: 24px;
  width: 11px;
  height: 11px;
  background: var(--bg-elevated);
  border-left: 1px solid var(--border);
  border-top: 1px solid var(--border);
  transform: rotate(45deg);
}
.rv-qq-card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
}
.rv-qq-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 6px var(--accent);
}
.rv-qq-heading {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--text-tertiary);
  text-transform: uppercase;
}
.rv-qq-qr {
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--border);
}
.rv-qq-qr img {
  display: block;
  width: 100%;
  height: auto;
}
.rv-qq-title {
  margin-top: 10px;
  font-weight: 700;
  font-size: 13px;
  color: var(--text-primary);
}
.rv-qq-sub {
  margin-top: 3px;
  font-size: 11px;
  color: var(--text-tertiary);
}
.rv-qqpop-enter-active,
.rv-qqpop-leave-active {
  transition: opacity 0.22s ease, transform 0.22s cubic-bezier(0.34, 1.56, 0.64, 1);
  transform-origin: top right;
}
.rv-qqpop-enter-from,
.rv-qqpop-leave-to {
  opacity: 0;
  transform: translateY(-8px) scale(0.94);
}

/* ── Dashboard Grid ── */
.dashboard-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(420px, 1fr));
  grid-template-rows: auto minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  align-items: stretch;
}

.dashboard-grid--busy {
  grid-template-rows: auto minmax(0, 1fr);
}

.dashboard-card {
  background: var(--bg-elevated);
  padding: 24px 28px;
  display: flex;
  flex-direction: column;
  gap: 20px;
  height: 100%;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.card-recognition-log {
  grid-column: 2;
  grid-row: 1 / span 2;
  border-left: 1px solid var(--border);
}

.card-uploads {
  border-top: 1px solid var(--border);
}

.card-recognition {
  min-height: 280px;
}

.card-recognition {
  height: 100%;
  align-self: stretch;
  overflow: hidden;
}

.card-uploads {
  min-height: 0;
  overflow: hidden;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 12px;
  flex-shrink: 0;
  min-width: 0;
}

.card-title {
  flex-shrink: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.card-header-right {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  flex-shrink: 0;
  min-width: 0;
  margin-left: auto;
}

.batch-select {
  width: 160px;
  max-width: 100%;
  min-width: 0;
}

.batch-select :deep(.n-base-selection) {
  min-width: 0;
}

.batch-select :deep(.n-base-selection-label) {
  padding-left: 6px;
  padding-right: 6px;
}

.card-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex: 1;
  min-height: 0;
  overflow: visible;
}

.card-recognition .card-body {
  flex: 0 0 auto;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: visible;
}

.card-recognition .card-body > .upload-container,
.card-recognition .rv-progress,
.card-recognition .rv-waiting-banner {
  flex-shrink: 0;
}

.card-footer {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px solid var(--border-light);
  flex-shrink: 0;
}

.card-recognition .card-footer {
  margin-top: 0;
  justify-content: flex-start;
  padding-top: 6px;
}

.dashboard-grid--busy .card-recognition {
  gap: 6px;
  padding: 18px 24px;
}

.dashboard-grid--busy .card-recognition .card-body {
  gap: 4px;
}

.dashboard-grid--busy .card-recognition .card-footer {
  padding-top: 4px;
}

@media (max-width: 920px) {
  .card-recognition .card-footer {
    gap: 8px;
  }
}

.page-nav {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.page-indicator {
  font-size: 12px;
  color: var(--text-tertiary);
  min-width: 40px;
  text-align: center;
}

.rv-progress {
  margin: 0;
}

.rv-waiting-banner {
  padding: 8px 12px;
  background: var(--accent-light);
  border-radius: var(--radius-sm);
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.5;
}

.ai-switch,
.instrument-select {
  min-height: 28px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-base);
  color: var(--text-secondary);
  font-size: 12px;
}

.instrument-select {
  padding-right: 4px;
}

.instrument-select-control {
  width: 92px;
}

.selection-count {
  min-height: 28px;
  display: inline-flex;
  align-items: center;
  padding: 0 8px;
  border: 1px solid var(--accent-light);
  border-radius: var(--radius-sm);
  background: var(--accent-light);
  color: var(--accent);
  font-size: 12px;
  font-weight: 500;
}

/* ── Uploads ── */
.uploads-list {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  align-content: flex-start;
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
}

.uploads-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 48px 0;
  color: var(--text-tertiary);
  font-size: 14px;
  flex: 1;
  justify-content: center;
}

.empty-icon {
  color: var(--border);
}

.upload-card {
  position: relative;
  cursor: pointer;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border);
  background: var(--bg-base);
  padding: 12px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
  min-width: 0;
}

.upload-card:hover {
  border-color: var(--accent);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.upload-card.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent);
}

.upload-card.selected {
  border-color: var(--accent);
  background: var(--accent-light);
}

.upload-card.processing {
  border-color: var(--warning);
}

.upload-card.waiting {
  border-color: var(--warning);
}

.upload-card.failed {
  border-color: var(--danger);
}

.upload-selected-mark {
  position: absolute;
  top: 4px;
  left: 4px;
  z-index: 2;
  color: var(--accent);
  background: var(--bg-base);
  border-radius: 999px;
}

.upload-del {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--bg-elevated);
  color: var(--text-tertiary);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.12s ease, background-color 0.12s ease, color 0.12s ease;
  z-index: 2;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

.upload-card:hover .upload-del {
  opacity: 1;
}

.upload-del:hover {
  background: var(--danger);
  color: #fff;
}

.upload-del:disabled {
  cursor: not-allowed;
  opacity: 0.35;
}

.upload-reupload {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: filter 0.12s ease;
  z-index: 2;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

.upload-reupload:hover {
  filter: brightness(0.9);
}

.upload-waiting-action {
  position: absolute;
  top: 4px;
  right: 4px;
  height: 20px;
  border: 0;
  border-radius: 999px;
  background: var(--warning);
  color: #1f2937;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 0 6px;
  cursor: pointer;
  font-size: 10px;
  font-weight: 600;
  z-index: 2;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18);
}

.upload-waiting-action:hover {
  filter: brightness(0.96);
}

.upload-thumb {
  width: 100%;
  aspect-ratio: 4 / 3;
  border-radius: var(--radius-sm);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-surface);
}

.upload-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.upload-info-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.upload-rotate {
  display: flex;
  flex: none;
  gap: 4px;
}

.upload-rotate-btn {
  width: 20px;
  height: 20px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--bg-elevated);
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.12s ease, border-color 0.12s ease,
    color 0.12s ease, opacity 0.12s ease;
}

.upload-rotate-btn:hover {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}

.upload-rotate-btn:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.upload-rotate-btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.upload-icon {
  color: var(--text-tertiary);
}

.upload-info {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.upload-name {
  font-size: 13px;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.upload-status {
  font-size: 12px;
  color: var(--text-tertiary);
}

.upload-status.completed { color: var(--success); }
.upload-status.failed { color: var(--danger); }
.upload-status.processing { color: var(--warning); }
.upload-status.waiting { color: var(--warning); }
.upload-status.unrecognized { color: var(--text-tertiary); }

.upload-mini-progress {
  height: 3px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--bg-surface);
}

.upload-mini-progress span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--warning);
  transition: width 0.2s ease;
}

@media (max-height: 840px) and (min-width: 1181px) {
  .dashboard-grid {
    grid-template-rows: auto minmax(0, 1fr);
  }

  .dashboard-grid--busy {
    grid-template-rows: auto minmax(0, 1fr);
  }

  .dashboard-card {
    padding: 20px 24px;
    gap: 12px;
  }

  .card-recognition {
    min-height: 260px;
  }

  .dashboard-grid--busy .card-recognition {
    gap: 6px;
    padding: 16px 20px;
  }

  .dashboard-grid--busy .card-recognition .card-body {
    gap: 4px;
  }

  .dashboard-grid--busy .card-recognition .card-footer {
    padding-top: 4px;
  }
}

@media (max-width: 1400px) and (min-width: 1181px) {
  .card-recognition .card-footer {
    flex-wrap: nowrap;
    gap: 6px;
    padding-top: 8px;
  }

  .card-recognition .card-footer :deep(.n-button) {
    padding: 0 6px;
    font-size: 12px;
  }

  .card-recognition .card-footer :deep(.n-button__icon) {
    display: none;
  }

  .card-recognition .ai-switch,
  .card-recognition .instrument-select {
    gap: 4px;
    padding: 0 5px;
    white-space: nowrap;
  }

  .card-recognition .instrument-select {
    padding-right: 2px;
  }

  .card-recognition .instrument-select-control {
    width: 72px;
  }

  .card-recognition .selection-count {
    display: none;
  }
}

@media (max-width: 1180px) {
  .dashboard-grid,
  .dashboard-grid--busy {
    grid-template-columns: 1fr;
    grid-template-rows: max-content 420px minmax(240px, 1fr);
  }

  .dashboard-card {
    height: auto;
  }

  .card-recognition-log {
    grid-column: 1;
    grid-row: 2;
    border-left: 0;
  }

  .dashboard-card + .dashboard-card {
    border-top: 1px solid var(--border);
  }

  .card-recognition {
    min-height: 260px;
  }

  .card-uploads {
    grid-row: 3;
    min-height: 240px;
  }
}

@media (max-width: 720px) {
  .dashboard-card {
    padding: 18px;
  }

  .card-header {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .card-header-right {
    width: 100%;
    justify-content: flex-start;
  }

  .uploads-list {
    grid-template-columns: 1fr;
  }
}
</style>
