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
              v-if="store.recognitionPages.length"
              class="page-nav"
            >
              <n-button
                size="small"
                quaternary
                :disabled="recognitionIndex <= 0"
                @click="stepRecognitionPage(-1)"
              >
                <template #icon>
                  <n-icon><ChevronBackOutline /></n-icon>
                </template>
              </n-button>
              <span class="page-indicator">{{ recognitionIndex + 1 }} / {{ store.recognitionPages.length }}</span>
              <n-button
                size="small"
                quaternary
                :disabled="recognitionIndex >= store.recognitionPages.length - 1"
                @click="stepRecognitionPage(1)"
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
            @click="recognize()"
          >
            <template #icon>
              <n-icon><ScanOutline /></n-icon>
            </template>
            {{ recognizeButtonText }}
          </n-button>
          <n-button
            size="small"
            :loading="store.activePageTaskCount > 0"
            :disabled="!startablePages.length"
            secondary
            @click="recognizeAllPages"
          >
            <template #icon>
              <n-icon><FlashOutline /></n-icon>
            </template>
            {{ t('recognize.toolbar.recognizeAll') }}
          </n-button>
          <div
            class="ai-switch"
            :title="t(settings.aiReviewEnabled ? 'recognize.toolbar.reviewHint' : 'issue.reviewDisabled')"
          >
            <span>{{ t('convert.review.action') }}</span>
            <n-switch
              v-model:value="store.autoReviewEnabled"
              :aria-label="t('recognize.toolbar.reviewHint')"
              :disabled="!settings.aiReviewEnabled"
              size="small"
            />
          </div>
          <n-button
            v-if="store.recognitionPages.some((page) => page.status === 'transcription_pending')"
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
          <NDropdown
            trigger="click"
            :options="options"
            @select="temporaryEngine = $event"
          >
            <NButton
              class="task-engine"
              size="small"
            >
              {{ names[taskEngine] }} ▾
            </NButton>
          </NDropdown>
        </div>
      </div>

      <!-- 最近上传 -->
      <div class="dashboard-card card-uploads">
        <div class="card-header">
          <div class="card-title">
            {{ t('recognize.card.uploads') }}
          </div>
          <n-button
            v-if="store.recognitionPages.length < store.currentBatchPages.length"
            text
            type="primary"
            size="small"
            @click="store.showAllRecognitionPages()"
          >
            {{ t('recognize.uploads.showAll') }}
          </n-button>
        </div>
        <div
          v-if="store.recognitionPages.length"
          ref="uploadsList"
          class="uploads-list"
        >
          <div
            v-for="page in store.recognitionPages"
            :key="page.id"
            :data-page-id="page.id"
            :class="['upload-card', page.status, {
              active: page.id === store.recognitionPage?.id,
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
              :title="t('recognize.uploads.hide')"
              :aria-label="t('recognize.uploads.hide')"
              @click.stop="hidePage(page)"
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
                <span :class="['upload-status', recognitionStatus(page)]">{{ statusText(page) }}</span>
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
          <span>{{ store.currentBatchPages.length ? t('recognize.uploads.allHidden') : t('recognize.uploads.empty') }}</span>
        </div>
      </div>

      <div class="dashboard-card card-recognition-log">
        <RecognitionTimeline
          :active="props.active"
          :batch-id="store.recognitionPage?.historyBatchId ?? null"
          :page-id="store.recognitionPage?.historyPageId ?? null"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useEngines } from '../composables/useEngines'
import type { Engine } from '../api/engines'
import { notice } from '../i18n/notice'
import { recognitionStatus } from '../utils/recognitionResults'
import FileUploader from '../components/FileUploader.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import type { SyntaxDiagnostic } from '../models/types'
import type { TaskPage } from '../models/workspace'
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
import { NButton, NDropdown, NIcon, NProgress, NSelect, NSwitch } from 'naive-ui'
import { t, present } from '../i18n'
import { useSettingsStore } from '../stores/settings'
import { useRecognitionLinks } from '../composables/useRecognitionLinks'
import { useRecognition } from '../composables/useRecognition'
import { useRecognitionThumbnails } from '../composables/recognition/useRecognitionThumbnails'
import { useRecognitionImages } from '../composables/recognition/useRecognitionImages'

const settings = useSettingsStore()
const store = useWorkspaceStore()
const log = useLogStore()
const { openWebsite, openGithub, qqOpen, qqWrapRef, toggleQq } = useRecognitionLinks()

const {
  instrumentProfile, selectedPageIds, activePublicationError,
  targetFromPage, instrumentProfileFromText, submitRecognitionTargets,
  resumeInterruptedRecognitionTasks, retryBatchTranscription,
} = useRecognition()
const {
  canRotateImage, isRotatingPage, rotatePageImage, onFileUploaded,
  reuploadForPage,
} = useRecognitionImages()

const props = withDefaults(defineProps<{
  active?: boolean
}>(), {
  active: true,
})
const emit = defineEmits<{ 'review-publication': [diagnostic: SyntaxDiagnostic] }>()

const recognitionTimeline = useRecognitionStore()
onMounted(() => { void recognitionTimeline.start() })
onUnmounted(() => recognitionTimeline.stop())
const { uploadsList, previewUrls } = useRecognitionThumbnails(props)

const batchOptions = computed(() =>
  store.batches.map((b, i) => ({
    label: b.sealed
      ? t('recognize.batch.sealed', { n: i + 1, label: b.label })
      : t('recognize.batch.draft', { label: b.label }),
    value: b.id,
  })),
)
const recognitionIndex = computed(() => store.recognitionPages.indexOf(store.recognitionPage!))
const activePages = computed(() => store.recognitionPages.filter((page) => page.status === 'processing'))
const startablePages = computed(() => store.recognitionPages.filter(isStartablePage))
const selectedPages = computed(() =>
  store.recognitionPages.filter((page) => selectedPageIds.value.has(page.id)),
)
const selectedPageCount = computed(() => selectedPages.value.length)
const selectedProcessingCount = computed(() =>
  selectedPages.value.filter((page) => page.status === 'processing').length,
)
const recognizeTargetPages = computed(() => {
  const selectedStartable = selectedPages.value.filter((page) => isStartablePage(page))
  if (selectedPages.value.length) return selectedStartable
  const page = store.recognitionPage
  return page && isStartablePage(page) ? [page] : []
})
const recognizeButtonLoading = computed(() =>
  selectedPages.value.length
    ? selectedProcessingCount.value > 0 && recognizeTargetPages.value.length === 0
    : store.recognitionPage?.status === 'processing',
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
  const pages = store.recognitionPages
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
  const page = pages.find((entry) => entry.id === store.recognitionPage?.id) ?? pages[0]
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
  if (page.status === 'failed' && !page.inputFileId) return t('recognize.status.needReupload')
  const map: Record<string, string> = {
    completed: t('recognize.status.completed'),
    review: t('recognize.status.review'),
    transcription_pending: t('recognize.transcription.pagePending'),
    failed: t('recognize.status.failed'),
    pending: t('recognize.status.pending'),
    unrecognized: t('recognize.status.unrecognized'),
  }
  return map[recognitionStatus(page)] ?? ''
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

function stepRecognitionPage(delta: number): void {
  const page = store.recognitionPages[recognitionIndex.value + delta]
  if (page) store.selectPageById(page.id)
}

function hidePage(page: TaskPage): void {
  if (!store.hideRecognitionPage(page.id)) return
  selectedPageIds.value.delete(page.id)
  log.addLog(notice('recognize.log.hidden', { name: page.inputFileName }))
}

const { selected, state, options, names, install, refresh } = useEngines()
const temporaryEngine = ref<Engine>()
const taskEngine = computed(() => temporaryEngine.value ?? selected.value)
watch([() => store.currentBatchId, selected], () => {
  temporaryEngine.value = undefined
})

async function submitPages(pages: TaskPage[]): Promise<void> {
  const targets = pages.map(page => targetFromPage(page, { resetInstrumentProfile: true }))
  if (!targets.length) return
  const engine = taskEngine.value
  await refresh()
  const needsEngine = targets.some(item => !/\.(xml|mxl|musicxml)$/i.test(item.inputFileName))
  if (needsEngine && !state.value.installed?.[engine] && !await install(engine)) return
  await submitRecognitionTargets(targets, 'omr', engine)
}

async function recognize(): Promise<void> {
  await submitPages(recognizeTargetPages.value)
}

async function recognizeAllPages(): Promise<void> {
  await submitPages(startablePages.value)
}

defineExpose({ retryBatchTranscription })
</script>

<style scoped src="../styles/RecognizeView.css"></style>
