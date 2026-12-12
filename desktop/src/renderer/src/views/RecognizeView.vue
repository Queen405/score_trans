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
import FileUploader from '../components/FileUploader.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { filesApi, type ImageRotationDirection } from '../api/files'
import { fetchImageThumbnailBlob, fetchPdfPageBlob, requireData } from '../api/client'
import type { SyntaxDiagnostic } from '../models/types'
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
import { NButton, NIcon, NProgress, NSelect, NSwitch, useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useRecognitionLinks } from '../composables/useRecognitionLinks'
import { useRecognition } from '../composables/useRecognition'


const store = useWorkspaceStore()
const log = useLogStore()
const message = useMessage()
const { openWebsite, openGithub, qqOpen, qqWrapRef, toggleQq } = useRecognitionLinks()

const aiVisionEnabled = ref(false)
const {
  instrumentProfile, selectedPageIds, activePublicationError, isPreviewable,
  targetFromPage, instrumentProfileFromText, submitRecognitionTargets,
  resumeInterruptedRecognitionTasks, retryBatchTranscription, errorMessage,
} = useRecognition()

const rotatingPageIds = ref<Set<string>>(new Set())
const reupload = useFileUpload()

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

<style scoped src="../styles/RecognizeView.css"></style>
