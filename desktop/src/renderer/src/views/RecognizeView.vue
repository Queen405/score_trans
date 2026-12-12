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
            <div class="upload-info">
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
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { filesApi, type ImageRotationDirection } from '../api/files'
import { notationApi } from '../api/notation'
import { fetchImageThumbnailBlob, fetchPdfPageBlob, requireData } from '../api/client'
import type { InstrumentProfileCatalog, SyntaxDiagnostic } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { notifyHistoryUpdated } from '../utils/historyEvents'
import { useFileUpload } from '../composables/useFileUpload'
import { uploadedInputPages } from '../utils/uploadedInput'
import type { UploadedInputPage } from '../models/types'
import RecognitionTimeline from '../components/RecognitionTimeline.vue'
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
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useRecognitionLinks } from '../composables/useRecognitionLinks'
import { useRecognition } from '../composables/useRecognition'


const store = useWorkspaceStore()
const log = useLogStore()
const message = useMessage()
const { openWebsite, openGithub, qqOpen, qqWrapRef, toggleQq } = useRecognitionLinks()

// 暂时隐藏乐器模式入口（仅界面，实现与后端 instrument_profile 参数完整保留）。
// 恢复显示：把这里改回 true 即可，无需改动其它代码。
const showInstrumentMode: boolean = false

const aiVisionEnabled = ref(false)
const {
  instrumentProfile, selectedPageIds, activePublicationError, isPreviewable,
  targetFromPage, instrumentProfileFromText, submitRecognitionTargets,
  resumeInterruptedRecognitionTasks, retryBatchTranscription, errorMessage,
} = useRecognition()

const instrumentCatalogs = ref<InstrumentProfileCatalog[]>([])
const rotatingPageIds = ref<Set<string>>(new Set())
const reupload = useFileUpload()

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
    log.addLog(t('recognize.log.loadInstrumentFailed', { detail: errorMessage(error) }), 'warn')
  }
})

const props = withDefaults(defineProps<{
  active?: boolean
}>(), {
  active: true,
})
const emit = defineEmits<{ 'review-publication': [diagnostic: SyntaxDiagnostic] }>()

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
      : event.message
  }
  return pages.length > 1
    ? t('recognize.progress.parallel', { n: pages.length })
    : page.progressMessage || t('recognize.progress.background')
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
    const label = t(direction === 'left'
      ? 'recognize.uploads.rotateLeft'
      : 'recognize.uploads.rotateRight')
    log.addLog(t('recognize.log.rotated', { name: result.filename, direction: label }))
  } catch (error: unknown) {
    message.error(t('recognize.message.rotateFailed', { detail: errorMessage(error) }))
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
    if (page.taskProgressStatus === 'completed') return page.progressMessage || t('recognize.progress.finalizingBatch')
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
  log.addLog(t('recognize.log.removed', { name: page.inputFileName }))
}

async function onFileUploaded(input: UploadedInputPage): Promise<void> {
  store.addInputPage(input.inputFileName, input.inputFileId, input)
  log.addLog(t('recognize.log.added', { name: input.inputFileName }))
}

function reuploadForPage(page: TaskPage): void {
  if (reupload.uploading.value) return
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.pdf,.png,.jpg,.jpeg,.tif,.tiff,.musicxml,.xml,.mxl,.txt'
  input.onchange = async () => {
    const file = input.files?.[0]
    if (!file) return
    log.addLog(t('recognize.log.reuploading', { name: file.name }))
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
        errorMessage: '',
      })
      log.addLog(t('recognize.log.reuploadSuccess', { name: inputFileName }))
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
