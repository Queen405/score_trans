<template>
  <div class="ai-assistant">
    <button
      v-show="showFab"
      ref="fabButton"
      :class="['ai-fab', { dragging: isFabDragging }, animationClass('fab')]"
      :style="fabStyle"
      type="button"
      :title="t('components.aiAssistant.assistant')"
      :aria-label="t('components.aiAssistant.assistant')"
      @click="handleFabKeyboardClick"
      @pointerdown="handleFabPointerDown"
      @pointermove="handleFabPointerMove"
      @pointerup="handleFabPointerUp"
      @pointercancel="handleFabPointerCancel"
    >
      <n-icon size="22">
        <ChatbubbleEllipsesOutline />
      </n-icon>
      <span
        v-if="assistant.hasActiveGenerations"
        class="ai-fab-active"
      />
    </button>

    <div
      v-if="showPanel"
      :class="['ai-panel', { 'sessions-collapsed': !sessionsOpen }, animationClass('panel')]"
      :style="panelAnimStyle"
      @keydown.esc="closePanel"
    >
      <aside :class="['ai-sessions', { hidden: !sessionsOpen }]">
        <div class="ai-sessions-head">
          <span>{{ t('components.aiAssistant.conversations') }}</span>
          <n-button
            size="tiny"
            quaternary
            :disabled="assistant.loading"
            @click="assistant.createSession()"
          >
            <template #icon>
              <n-icon><AddOutline /></n-icon>
            </template>
          </n-button>
        </div>
        <div class="ai-session-search">
          <n-input
            v-model:value="sessionQuery"
            size="tiny"
            :placeholder="t('components.aiAssistant.searchConversations')"
          />
        </div>
        <div class="ai-session-list">
          <div
            v-for="session in filteredSessions"
            :key="session.id"
            :class="['ai-session-item', { active: session.id === assistant.currentSessionId }]"
            role="button"
            tabindex="0"
            @click="assistant.selectSession(session.id)"
            @keydown.enter.prevent="assistant.selectSession(session.id)"
            @keydown.space.prevent="assistant.selectSession(session.id)"
          >
            <span>{{ session.title }}</span>
            <button
              class="ai-session-delete"
              type="button"
              :title="t('common.action.rename')"
              @click.stop="openRenameSession(session.id, session.title)"
            >
              <n-icon size="13">
                <PencilOutline />
              </n-icon>
            </button>
            <n-popconfirm
              :show-icon="false"
              @positive-click="deleteSession(session.id)"
            >
              <template #trigger>
                <button
                  class="ai-session-delete"
                  type="button"
                  :title="t('common.action.delete')"
                  @click.stop
                >
                  <n-icon size="13">
                    <TrashOutline />
                  </n-icon>
                </button>
              </template>
              {{ t('components.aiAssistant.confirmDeleteSession') }}
            </n-popconfirm>
          </div>
          <div
            v-if="!filteredSessions.length && !assistant.loading"
            class="ai-empty-small"
          >
            {{ t('components.aiAssistant.emptyConversations') }}
          </div>
        </div>
        <div
          v-if="assistant.sessions.length"
          class="ai-session-clear"
        >
          <n-popconfirm
            :show-icon="false"
            @positive-click="clearAllSessions"
          >
            <template #trigger>
              <button
                type="button"
                :disabled="assistant.hasActiveGenerations"
              >
                {{ t('components.aiAssistant.clearConversations') }}
              </button>
            </template>
            {{ t('components.aiAssistant.confirmClearConversations') }}
          </n-popconfirm>
        </div>
      </aside>

      <section class="ai-chat">
        <header
          ref="panelHead"
          :class="['ai-head', { grabbing: isPanelDragging }]"
          @pointerdown="handlePanelPointerDown"
          @pointermove="handlePanelPointerMove"
          @pointerup="handlePanelPointerUp"
          @pointercancel="handlePanelPointerCancel"
        >
          <div class="ai-head-left">
            <button
              class="ai-icon-btn"
              type="button"
              :title="t('components.aiAssistant.history')"
              @click="sessionsOpen = !sessionsOpen"
            >
              <n-icon><TimeOutline /></n-icon>
            </button>
            <span>{{ t('components.aiAssistant.assistant') }}</span>
          </div>
          <div class="ai-head-actions">
            <label
              class="ai-think-master"
              :title="t('components.aiAssistant.thinkMasterTitle')"
            >
              <input
                v-model="showThinking"
                type="checkbox"
              >
              <span>{{ t('components.aiAssistant.thinking') }}</span>
            </label>
            <button
              class="ai-icon-btn"
              type="button"
              :title="t('components.aiAssistant.exportConversation')"
              :disabled="!assistant.currentSessionId"
              @click="exportCurrentSession"
            >
              <n-icon><DownloadOutline /></n-icon>
            </button>
            <button
              class="ai-icon-btn"
              type="button"
              :title="t('components.aiAssistant.collapse')"
              @click="closePanel"
            >
              <n-icon><CloseOutline /></n-icon>
            </button>
          </div>
        </header>

        <div
          v-if="assistant.error"
          class="ai-error"
          role="alert"
        >
          {{ assistant.error }}
        </div>
        <div
          ref="messageBody"
          class="ai-messages"
          aria-live="polite"
          aria-atomic="false"
          @scroll="handleMessagesScroll"
        >
          <div
            v-if="assistant.loading"
            class="ai-center"
          >
            <n-spin size="small" />
          </div>
          <div
            v-else-if="!assistant.messages.length"
            class="ai-empty"
          >
            <n-icon size="32">
              <ChatbubbleEllipsesOutline />
            </n-icon>
            <span>{{ t('components.aiAssistant.emptyHint') }}</span>
          </div>
          <button
            v-if="assistant.hasMoreMessages"
            class="ai-load-older"
            type="button"
            :disabled="assistant.loadingMoreMessages"
            @click="loadOlderMessages"
          >
            {{ t('components.aiAssistant.loadOlder') }}
          </button>
          <assistant-message-list
            :messages="assistant.messages"
            :show-thinking="showThinking"
            @preview="openEditProposal"
            @regenerate="regenerateMessage"
            @edit="editUserMessage"
          />
          <div
            v-if="showTyping"
            class="ai-message assistant pending"
          >
            <div class="ai-typing">
              <span /><span /><span />
            </div>
          </div>
        </div>

        <div
          v-if="assistant.activeRun"
          class="ai-run-meta"
        >
          <span v-if="activeRunContextLabel">{{ activeRunContextLabel }}</span>
          <span v-if="assistant.activeRun.model">{{ assistant.activeRun.model }}</span>
          <span
            v-if="assistant.activity"
            class="ai-agent-activity"
          >
            {{ t('components.aiAssistant.repairing', {
              count: assistant.activity.round,
              errors: assistant.activity.error_count,
            }) }}
          </span>
          <span v-else-if="assistant.activeRun.repair_count">
            {{ t('components.aiAssistant.repaired', { count: assistant.activeRun.repair_count }) }}
          </span>
          <span
            v-if="assistant.activeRun.validation_error_count"
            class="ai-context-truncated"
          >
            {{ t('components.aiAssistant.remainingErrors', { count: assistant.activeRun.validation_error_count }) }}
          </span>
          <span v-if="activeRunDuration">
            {{ t('components.aiAssistant.runDuration', { seconds: activeRunDuration }) }}
          </span>
          <span v-if="activeRunTokens">
            {{ t('components.aiAssistant.runTokens', { count: activeRunTokens }) }}
          </span>
          <span
            v-if="assistant.activeRun.context_truncated"
            class="ai-context-truncated"
          >
            {{ t('components.aiAssistant.contextTruncated') }}
          </span>
        </div>
        <button
          v-if="lastAppliedEdit"
          class="ai-undo-edit"
          type="button"
          @click="undoLastEdit"
        >
          {{ t('components.aiAssistant.undoEdit') }}
        </button>
        <div class="ai-compose">
          <label class="ai-context">
            <input
              v-model="includeCurrentJianpu"
              type="checkbox"
              :disabled="!hasCurrentJianpu"
            >
            <span :title="includeJianpuLabel">{{ includeJianpuLabel }}</span>
          </label>
          <div class="ai-agent-actions">
            <button
              type="button"
              :disabled="!hasCurrentJianpu || assistant.sending"
              @click="fixCurrentPage"
            >
              {{ t('components.aiAssistant.fixCurrentPage') }}
            </button>
            <button
              type="button"
              :disabled="!hasCurrentJianpu || !hasEditorSelection || assistant.sending"
              @click="editSelection"
            >
              {{ t('components.aiAssistant.editSelection') }}
            </button>
          </div>
          <p class="ai-capability-hint">
            {{ t('components.aiAssistant.capabilityHint') }}
          </p>
          <div class="ai-input-row">
            <n-input
              ref="assistantInput"
              v-model:value="draft"
              type="textarea"
              size="small"
              :autosize="{ minRows: 1, maxRows: 4 }"
              :placeholder="t('components.aiAssistant.inputPlaceholder')"
              :disabled="assistant.sending"
              @keydown.enter.exact.prevent="send"
            />
            <n-button
              v-if="assistant.sending"
              size="small"
              :title="t('components.aiAssistant.stopGenerate')"
              @click="stopSending"
            >
              <template #icon>
                <n-icon><CloseOutline /></n-icon>
              </template>
            </n-button>
            <n-button
              v-else
              type="primary"
              size="small"
              :disabled="!draft.trim()"
              @click="send"
            >
              <template #icon>
                <n-icon><SendOutline /></n-icon>
              </template>
            </n-button>
          </div>
        </div>
      </section>
      <n-modal
        v-model:show="renameVisible"
        preset="card"
        :title="t('components.aiAssistant.renameConversation')"
        style="width: min(420px, calc(100vw - 48px))"
      >
        <n-input
          v-model:value="renameTitle"
          @keydown.enter="renameCurrentSession"
        />
        <template #footer>
          <div class="ai-proposal-actions">
            <n-button @click="renameVisible = false">
              {{ t('common.action.cancel') }}
            </n-button>
            <n-button
              type="primary"
              :disabled="!renameTitle.trim()"
              @click="renameCurrentSession"
            >
              {{ t('common.action.confirm') }}
            </n-button>
          </div>
        </template>
      </n-modal>
      <n-modal
        v-model:show="proposalVisible"
        preset="card"
        class="ai-proposal-modal"
        :title="t('components.aiAssistant.previewEdit')"
        :bordered="false"
      >
        <n-alert
          v-if="proposalStale"
          type="warning"
        >
          {{ t('components.aiAssistant.editStale') }}
        </n-alert>
        <n-alert
          v-else-if="proposalValidation.error"
          type="error"
        >
          {{ proposalValidation.error }}
        </n-alert>
        <n-alert
          v-else-if="proposalValidation.errorCount"
          type="error"
        >
          {{ t('components.aiAssistant.editSyntaxErrors', { count: proposalValidation.errorCount }) }}
        </n-alert>
        <n-alert
          v-else-if="proposalValidation.warningCount"
          type="warning"
        >
          {{ t('components.aiAssistant.editSyntaxWarnings', { count: proposalValidation.warningCount }) }}
        </n-alert>
        <div
          v-if="proposalValidation.loading"
          class="ai-center"
        >
          <n-spin size="small" />
        </div>
        <assistant-diff-review
          v-else
          :hunks="reviewHunks"
          @set="setHunkStatus"
          @all="setAllHunks"
        />
        <template #footer>
          <div class="ai-proposal-actions">
            <n-button @click="proposalVisible = false">
              {{ t('common.action.cancel') }}
            </n-button>
            <n-button
              type="primary"
              :disabled="!canApplyProposal"
              @click="applyEditProposal"
            >
              {{ t('components.aiAssistant.applyAccepted', { count: acceptedHunkCount }) }}
            </n-button>
          </div>
        </template>
      </n-modal>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import { useMessage } from 'naive-ui'
import { requireData } from '../api/client'
import { aiApi } from '../api/ai'
import { syntaxApi } from '../api/syntax'
import { useAssistantStore } from '../stores/assistant'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { locale, t } from '../i18n'
import { jianpuPageTextAtIndex, replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import {
  applyAssistantHunks,
  buildAssistantEditHunks,
  extractAssistantEditProposal,
  type AssistantEditHunk,
  type AssistantEditProposal,
  type AssistantHunkStatus,
} from '../utils/assistantEdits'
import { buildAssistantContext } from '../utils/assistantContext'
import { loadAssistantDraft, saveAssistantDraft } from '../utils/assistantDrafts'
import { hashJianpuText } from '../utils/jianpuTextState'
import {
  AddOutline,
  ChatbubbleEllipsesOutline,
  CloseOutline,
  SendOutline,
  TimeOutline,
  TrashOutline,
  PencilOutline,
  DownloadOutline,
} from '@vicons/ionicons5'
import AssistantMessageList from './AssistantMessageList.vue'
import AssistantDiffReview from './AssistantDiffReview.vue'
import { NAlert, NButton, NIcon, NInput, NModal, NPopconfirm, NSpin } from 'naive-ui'

const assistant = useAssistantStore()
const task = useWorkspaceStore()
const settings = useSettingsStore()
const syntax = useSyntaxDiagnosticsStore()
const notification = useMessage()

const open = computed(() => animPhase.value === 'open' || animPhase.value === 'opening')
const sessionsOpen = ref(true)
const sessionQuery = ref('')
const filteredSessions = computed(() => {
  const query = sessionQuery.value.trim().toLocaleLowerCase()
  return query
    ? assistant.sessions.filter((session) => session.title.toLocaleLowerCase().includes(query))
    : assistant.sessions
})
const renameSessionId = ref('')
const renameTitle = ref('')
const renameVisible = ref(false)
const draft = ref('')
const includeCurrentJianpu = ref(true)
const currentAssistantJianpuText = computed(() => {
  if (task.currentBatchId === null) return task.jianpuText
  const pages = task.currentBatchPages
  const localIndex = Math.max(0, pages.indexOf(task.currentPage))
  return jianpuPageTextAtIndex(
    task.currentBatchJianpuText,
    localIndex,
    task.currentPage?.jianpuText ?? '',
  )
})
const hasCurrentJianpu = computed(() => currentAssistantJianpuText.value.trim().length > 0)
const hasEditorSelection = computed(() => (
  task.editorSelection !== null && task.editorSelection.end > task.editorSelection.start
))
const activeRunDuration = computed(() => {
  const duration = assistant.activeRun?.duration_ms ?? 0
  return duration > 0 ? (duration / 1000).toFixed(1) : ''
})
const activeRunTokens = computed(() => assistant.activeRun?.usage?.total_tokens ?? 0)

const activeRunContextLabel = computed(() => {
  const context = assistant.activeRun?.context
  if (!context || !context.jianpu_text) return ''
  const page = (context.page_index ?? 0) + 1
  return context.page_name
    ? t('components.aiAssistant.runPageWithName', { page, name: context.page_name })
    : t('components.aiAssistant.runPage', { page })
})

const includeJianpuLabel = computed(() => {
  if (!hasCurrentJianpu.value) return t('components.aiAssistant.noJianpuToAttach')
  const pages = task.currentBatchPages
  const page = task.currentPage
  const base = t('components.aiAssistant.attachCurrentJianpu')
  if (!page) return base
  const index = pages.indexOf(page)
  const name = page.inputFileName
  if (!name) {
    return index >= 0 && pages.length > 1
      ? base + t('components.aiAssistant.attachWithPage', { current: index + 1, total: pages.length })
      : base
  }
  const suffix = pages.length > 1
    ? t('components.aiAssistant.attachPageWithName', { current: index + 1, total: pages.length, name })
    : t('components.aiAssistant.attachWithName', { name })
  return base + suffix
})
const messageBody = ref<HTMLElement | null>(null)
const autoScrollEnabled = ref(true)
const proposalVisible = ref(false)
const proposal = ref<AssistantEditProposal | null>(null)
const proposalCurrentText = ref('')
const proposalStale = ref(false)
const proposalSequence = ref(0)
const proposalValidation = ref({
  loading: false,
  error: '',
  errorCount: 0,
  warningCount: 0,
})
const reviewHunks = ref<AssistantEditHunk[]>([])
const acceptedHunkCount = computed(() => (
  reviewHunks.value.filter((hunk) => hunk.status === 'accepted').length
))
const canApplyProposal = computed(() => (
  proposal.value !== null
  && acceptedHunkCount.value > 0
  && !proposalStale.value
  && !proposalValidation.value.loading
  && !proposalValidation.value.error
  && proposalValidation.value.errorCount === 0
  && proposal.value.proposedText !== proposalCurrentText.value
))

interface AppliedEditSnapshot {
  batchId: string | null
  pageId: string
  pageIndex: number
  beforeText: string
  afterText: string
  afterHash: string
  beforeDirty: boolean
  beforeRenderIds: string[]
  beforeSvg: string
  beforeSvgIds: string[]
}
const lastAppliedEdit = ref<AppliedEditSnapshot | null>(null)

const showThinking = ref(true)
const isFabDragging = ref(false)
const isPanelDragging = ref(false)
const panelWasDragged = ref(false)
const fabLeft = ref(0)
const fabTop = ref(0)
const panelLeft = ref(24)
const panelTop = ref(48)
const panelHead = ref<HTMLElement | null>(null)
const fabButton = ref<HTMLButtonElement | null>(null)
const assistantInput = ref<{ focus: () => void } | null>(null)
const showTyping = computed(() => (
  assistant.sending &&
  assistant.currentSessionId === assistant.streamSessionId &&
  !assistant.messages.some((item) => item.role === 'assistant' && item.id < 0 && item.content.trim())
))
const fabStyle = computed(() => ({
  left: `${fabLeft.value}px`,
  top: `${fabTop.value}px`,
}))
const panelStyle = computed((): CSSProperties => ({
  left: `${panelLeft.value}px`,
  top: `${panelTop.value}px`,
  right: 'auto',
  bottom: 'auto',
}))

// Transition state — single source of truth
type AnimPhase = 'idle' | 'opening' | 'open' | 'closing'
const ANIM_MS = 280
const animPhase = ref<AnimPhase>('idle')
const showPanel = ref(false)
const animOrigin = ref({ x: 0, y: 0 })
let animationTimer: ReturnType<typeof setTimeout> | null = null

/** FAB is visible when not in the 'open' phase (i.e. idle, opening, closing). */
const showFab = computed(() => animPhase.value !== 'open')

/** Panel is mounted during 'opening', 'open', 'closing'. */
watch(animPhase, (phase) => {
  if (phase === 'opening' || phase === 'closing') {
    showPanel.value = true
  }
})

/** Compute transform-origin for the panel based on the FAB's current position. */
const panelAnimStyle = computed(() => {
  const base = { ...panelStyle.value }
  if (animPhase.value === 'opening' || animPhase.value === 'closing') {
    base.transformOrigin = `${animOrigin.value.x}px ${animOrigin.value.y}px`
  }
  return base
})

function animationClass(target: 'fab' | 'panel'): string {
  switch (animPhase.value) {
    case 'opening': return target === 'fab' ? 'anim-fab-exit' : 'anim-panel-enter'
    case 'closing': return target === 'fab' ? 'anim-fab-enter' : 'anim-panel-exit'
    default: return ''
  }
}

function finishAnim(phase: AnimPhase): void {
  if (animPhase.value !== phase) return // user clicked during animation
  if (phase === 'opening') {
    animPhase.value = 'open'
  } else {
    showPanel.value = false
    animPhase.value = 'idle'
  }
}

function scheduleAnimationFinish(phase: AnimPhase): void {
  if (animationTimer !== null) clearTimeout(animationTimer)
  animationTimer = setTimeout(() => {
    animationTimer = null
    finishAnim(phase)
  }, ANIM_MS)
}

function openPanel(): void {
  panelWasDragged.value = false
  positionPanelNearFab()
  animOrigin.value = {
    x: fabLeft.value + FAB_SIZE / 2 - panelLeft.value,
    y: fabTop.value + FAB_SIZE / 2 - panelTop.value,
  }
  animPhase.value = 'opening'
  autoScrollEnabled.value = true
  if (!assistant.sessions.length) assistant.loadSessions()
  nextTick(() => {
    scrollToBottom()
    assistantInput.value?.focus()
  })
  scheduleAnimationFinish('opening')
}

function closePanel(): void {
  if (panelWasDragged.value) {
    anchorFabToPanel()
  }
  animOrigin.value = {
    x: fabLeft.value + FAB_SIZE / 2 - panelLeft.value,
    y: fabTop.value + FAB_SIZE / 2 - panelTop.value,
  }
  animPhase.value = 'closing'
  scheduleAnimationFinish('closing')
  nextTick(() => fabButton.value?.focus())
}

/** When closing the panel, move the FAB to the panel's current location so the bubble follows. */
function anchorFabToPanel(): void {
  const size = getPanelSize()
  const preferLeftSide = panelLeft.value + size.width / 2 < (SIDEBAR_WIDTH + window.innerWidth) / 2
  const nextLeft = preferLeftSide
    ? panelLeft.value
    : panelLeft.value + size.width - FAB_SIZE
  const nextTop = panelTop.value + size.height / 2 - FAB_SIZE / 2
  fabLeft.value = clamp(nextLeft, fabBoundsLeft(), fabBoundsRight())
  fabTop.value = clamp(nextTop, fabBoundsTop(), fabBoundsBottom())
  settleFabPosition()
}

const FAB_SIZE = 46
const FAB_MARGIN = 10
const FAB_SNAP_DISTANCE = 104
const FAB_POSITION_KEY = 'score-trans-ai-assistant-fab'
const PANEL_GAP = 10
const FAB_DOCK_REVEAL = FAB_SIZE / 2 // pixels visible when half-docked

/** Layout boundaries — FAB must stay inside the main content area (right of sidebar, below titlebar). */
const SIDEBAR_WIDTH = 52
const TITLEBAR_HEIGHT = 38

/** Fully inside left boundary. */
function fabBoundsLeft(): number {
  return SIDEBAR_WIDTH + FAB_MARGIN
}
/** Fully inside right boundary. */
function fabBoundsRight(): number {
  return window.innerWidth - FAB_SIZE - FAB_MARGIN
}
/** Fully inside top boundary. */
function fabBoundsTop(): number {
  return TITLEBAR_HEIGHT + FAB_MARGIN
}
/** Fully inside bottom boundary. */
function fabBoundsBottom(): number {
  return window.innerHeight - FAB_SIZE - FAB_MARGIN
}

/** Half-docked left (FAB peeks from left edge of main content). */
function dockLeft(): number {
  return SIDEBAR_WIDTH + FAB_DOCK_REVEAL - FAB_SIZE
}
/** Half-docked right. */
function dockRight(): number {
  return window.innerWidth - FAB_DOCK_REVEAL
}

let fabDrag:
  | {
      pointerId: number
      startX: number
      startY: number
      startLeft: number
      startTop: number
      moved: boolean
    }
  | null = null

let panelDrag:
  | {
      pointerId: number
      startX: number
      startY: number
      startLeft: number
      startTop: number
    }
  | null = null

watch(
  () => assistant.currentSessionId,
  (next, previous) => {
    if (previous !== next) saveAssistantDraft(previous, draft.value)
    draft.value = loadAssistantDraft(next)
  },
  { flush: 'sync' },
)
watch(draft, (value) => saveAssistantDraft(assistant.currentSessionId, value))

onMounted(() => {
  initFabPosition()
  window.addEventListener('resize', handleWindowResize)
  assistant.loadSessions()
})

onUnmounted(() => {
  assistant.abortStream()
  if (animationTimer !== null) {
    clearTimeout(animationTimer)
    animationTimer = null
  }
  window.removeEventListener('resize', handleWindowResize)
})

watch(
  () => [assistant.messages.map((item) => `${item.id}:${item.content.length}`).join('|'), assistant.sending, open.value],
  () => {
    if (!open.value || !autoScrollEnabled.value) return
    nextTick(scrollToBottom)
  },
)

function handleFabKeyboardClick(event: MouseEvent): void {
  if (event.detail === 0) openPanel()
}

function handleFabPointerDown(event: PointerEvent): void {
  if (event.button !== 0) return
  const target = event.currentTarget as HTMLElement
  target.setPointerCapture(event.pointerId)
  isFabDragging.value = true
  fabDrag = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    startLeft: fabLeft.value,
    startTop: fabTop.value,
    moved: false,
  }
}

function handleFabPointerMove(event: PointerEvent): void {
  if (!fabDrag || fabDrag.pointerId !== event.pointerId) return
  const dx = event.clientX - fabDrag.startX
  const dy = event.clientY - fabDrag.startY
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) fabDrag.moved = true
  fabLeft.value = clamp(fabDrag.startLeft + dx, dockLeft(), dockRight())
  fabTop.value = clamp(fabDrag.startTop + dy, fabBoundsTop(), fabBoundsBottom())
}

function handleFabPointerUp(event: PointerEvent): void {
  if (!fabDrag || fabDrag.pointerId !== event.pointerId) return
  const moved = fabDrag.moved
  endFabDrag(event)
  if (moved) {
    settleFabPosition()
  } else {
    openPanel()
  }
}

function handleFabPointerCancel(event: PointerEvent): void {
  endFabDrag(event)
  settleFabPosition()
}

function endFabDrag(event: PointerEvent): void {
  const target = event.currentTarget as HTMLElement
  if (target.hasPointerCapture(event.pointerId)) target.releasePointerCapture(event.pointerId)
  isFabDragging.value = false
  fabDrag = null
}

function handlePanelPointerDown(event: PointerEvent): void {
  if (event.button !== 0) return
  const target = event.target as HTMLElement | null
  if (target?.closest('button, label, input, a')) return
  panelHead.value?.setPointerCapture(event.pointerId)
  isPanelDragging.value = true
  panelDrag = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    startLeft: panelLeft.value,
    startTop: panelTop.value,
  }
}

function handlePanelPointerMove(event: PointerEvent): void {
  if (!panelDrag || panelDrag.pointerId !== event.pointerId) return
  const dx = event.clientX - panelDrag.startX
  const dy = event.clientY - panelDrag.startY
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) panelWasDragged.value = true
  const size = getPanelSize()
  panelLeft.value = clamp(
    panelDrag.startLeft + dx,
    SIDEBAR_WIDTH + PANEL_GAP,
    window.innerWidth - size.width - PANEL_GAP,
  )
  panelTop.value = clamp(
    panelDrag.startTop + dy,
    TITLEBAR_HEIGHT + PANEL_GAP,
    window.innerHeight - size.height - PANEL_GAP,
  )
}

function handlePanelPointerUp(event: PointerEvent): void {
  if (!panelDrag || panelDrag.pointerId !== event.pointerId) return
  endPanelDrag(event)
}

function handlePanelPointerCancel(event: PointerEvent): void {
  endPanelDrag(event)
}

function endPanelDrag(event: PointerEvent): void {
  if (panelHead.value?.hasPointerCapture(event.pointerId)) {
    panelHead.value.releasePointerCapture(event.pointerId)
  }
  isPanelDragging.value = false
  panelDrag = null
}

function initFabPosition(): void {
  const saved = localStorage.getItem(FAB_POSITION_KEY)
  if (saved) {
    try {
      const parsed = JSON.parse(saved) as {
        relX?: number; relY?: number; left?: number; top?: number
        dock?: 'left' | 'right' | null
      }
      // Restore half-dock state if saved
      if (parsed.dock === 'left') {
        fabLeft.value = dockLeft()
        fabTop.value = clamp(
          parsed.relY !== undefined ? fromRelative(0, parsed.relY).top : fabBoundsTop(),
          fabBoundsTop(), fabBoundsBottom(),
        )
        return
      }
      if (parsed.dock === 'right') {
        fabLeft.value = dockRight()
        fabTop.value = clamp(
          parsed.relY !== undefined ? fromRelative(0, parsed.relY).top : fabBoundsTop(),
          fabBoundsTop(), fabBoundsBottom(),
        )
        return
      }

      let relX = parsed.relX
      let relY = parsed.relY

      // 兼容旧格式（绝对像素）
      if (relX === undefined && parsed.left !== undefined) {
        const maxW = Math.max(1, window.innerWidth - FAB_SIZE)
        relX = (parsed.left ?? 0) / maxW
      }
      if (relY === undefined && parsed.top !== undefined) {
        const maxH = Math.max(1, window.innerHeight - FAB_SIZE)
        relY = (parsed.top ?? 0) / maxH
      }

      const { left, top } = fromRelative(relX ?? 1, relY ?? 1)
      fabLeft.value = clamp(left, fabBoundsLeft(), fabBoundsRight())
      fabTop.value = clamp(top, fabBoundsTop(), fabBoundsBottom())
      return
    } catch {
      localStorage.removeItem(FAB_POSITION_KEY)
    }
  }
  fabLeft.value = defaultFabLeft()
  fabTop.value = defaultFabTop()
}

function handleWindowResize(): void {
  initFabPosition()
  if (open.value) positionPanelNearFab()
}

function settleFabPosition(): void {
  // Allow snapping to half-dock on left/right edges of main content
  const dockLeftEdge = fabBoundsLeft()
  const dockRightEdge = fabBoundsRight()

  let dock: 'left' | 'right' | null = null
  if (fabLeft.value - dockLeftEdge <= FAB_SNAP_DISTANCE) {
    fabLeft.value = dockLeft()
    dock = 'left'
  } else if (dockRightEdge - fabLeft.value <= FAB_SNAP_DISTANCE) {
    fabLeft.value = dockRight()
    dock = 'right'
  } else {
    fabLeft.value = clamp(fabLeft.value, fabBoundsLeft(), fabBoundsRight())
  }
  fabTop.value = clamp(fabTop.value, fabBoundsTop(), fabBoundsBottom())
  persistFabPosition(dock)
}

function persistFabPosition(dock?: 'left' | 'right' | null): void {
  const { relX, relY } = toRelative(fabLeft.value, fabTop.value)
  localStorage.setItem(FAB_POSITION_KEY, JSON.stringify({ relX, relY, dock: dock ?? null }))
}

function toRelative(left: number, top: number): { relX: number; relY: number } {
  const maxW = Math.max(1, window.innerWidth - FAB_SIZE)
  const maxH = Math.max(1, window.innerHeight - FAB_SIZE)
  return {
    relX: left / maxW,
    relY: top / maxH,
  }
}

function fromRelative(relX: number, relY: number): { left: number; top: number } {
  const maxW = Math.max(1, window.innerWidth - FAB_SIZE)
  const maxH = Math.max(1, window.innerHeight - FAB_SIZE)
  return {
    left: relX * maxW,
    top: relY * maxH,
  }
}

function defaultFabLeft(): number {
  return dockRight()
}

function defaultFabTop(): number {
  return fabBoundsBottom()
}

function clamp(value: number, min: number, max: number): number {
  if (max < min) return min
  return Math.min(max, Math.max(min, value))
}

function positionPanelNearFab(): void {
  const size = getPanelSize()
  const anchorCenterX = fabLeft.value + FAB_SIZE / 2
  const preferLeftSide = anchorCenterX < (SIDEBAR_WIDTH + window.innerWidth) / 2
  const nextLeft = preferLeftSide
    ? fabLeft.value
    : fabLeft.value + FAB_SIZE - size.width
  const nextTop = fabTop.value + FAB_SIZE / 2 - size.height / 2
  panelLeft.value = clamp(nextLeft, SIDEBAR_WIDTH + PANEL_GAP, window.innerWidth - size.width - PANEL_GAP)
  panelTop.value = clamp(nextTop, TITLEBAR_HEIGHT + PANEL_GAP, window.innerHeight - size.height - PANEL_GAP)
}

function getPanelSize(): { width: number; height: number } {
  if (window.innerWidth <= 760) {
    return {
      width: Math.max(0, window.innerWidth - 28),
      height: Math.max(0, window.innerHeight - 92),
    }
  }
  return {
    width: Math.min(760, window.innerWidth - 96),
    height: Math.min(620, window.innerHeight - 116),
  }
}

async function regenerateMessage(messageId: number): Promise<void> {
  const index = assistant.messages.findIndex((item) => item.id === messageId)
  const message = assistant.messages[index]
  if (index < 0 || !message?.run_id) return
  const user = assistant.messages.slice(0, index).reverse().find(
    (item) => item.role === 'user' && item.run_id === message.run_id,
  )
  if (!user) return
  try {
    const run = await requireData(aiApi.getChatRun(message.run_id))
    await assistant.send(user.content, run.context ?? undefined, showThinking.value)
  } catch (e: unknown) {
    notification.error(e instanceof Error ? e.message : String(e))
  }
}

function editUserMessage(messageId: number): void {
  const message = assistant.messages.find((item) => item.id === messageId)
  if (message?.role !== 'user') return
  draft.value = message.content
  nextTick(() => assistantInput.value?.focus())
}

function openRenameSession(sessionId: string, title: string): void {
  renameSessionId.value = sessionId
  renameTitle.value = title
  renameVisible.value = true
}

async function renameCurrentSession(): Promise<void> {
  if (!renameSessionId.value || !renameTitle.value.trim()) return
  try {
    await assistant.renameSession(renameSessionId.value, renameTitle.value.trim())
    renameVisible.value = false
  } catch (e: unknown) {
    notification.error(e instanceof Error ? e.message : String(e))
  }
}

async function clearAllSessions(): Promise<void> {
  try {
    await assistant.clearSessions()
    notification.success(t('components.aiAssistant.clearedConversations'))
  } catch (e: unknown) {
    notification.error(e instanceof Error ? e.message : String(e))
  }
}

async function exportCurrentSession(): Promise<void> {
  const sessionId = assistant.currentSessionId
  const session = assistant.sessions.find((item) => item.id === sessionId)
  if (!session) return
  try {
    const [messages, runs] = await Promise.all([
      requireData(aiApi.getChatMessages(sessionId)),
      requireData(aiApi.listChatRuns(sessionId)),
    ])
    const blob = new Blob([JSON.stringify({ session, messages, runs }, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `score-trans-chat-${sessionId}.json`
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (e: unknown) {
    notification.error(e instanceof Error ? e.message : String(e))
  }
}

async function openEditProposal(messageId: number): Promise<void> {
  const message = assistant.messages.find((item) => item.id === messageId)
  if (!message?.run_id) return
  const requestSequence = ++proposalSequence.value
  try {
    const run = assistant.activeRun?.id === message.run_id
      ? assistant.activeRun
      : await requireData(aiApi.getChatRun(message.run_id))
    const extracted = extractAssistantEditProposal(message, run)
    if (!extracted) {
      notification.warning(t('components.aiAssistant.noEditProposal'))
      return
    }
    proposal.value = extracted
    proposalCurrentText.value = currentAssistantJianpuText.value
    reviewHunks.value = buildAssistantEditHunks(extracted.baseText, extracted.proposedText)
    proposalVisible.value = true
    proposalValidation.value = { loading: true, error: '', errorCount: 0, warningCount: 0 }

    const currentHash = await hashJianpuText(proposalCurrentText.value)
    proposalStale.value = (
      task.currentBatchId !== extracted.targetBatchId
      || (task.currentPage?.id ?? '') !== extracted.targetPageId
      || currentHash !== extracted.baseHash
    )
    const validation = await requireData(syntaxApi.validate({
      jianpu_text: extracted.baseText,
    }))
    if (requestSequence !== proposalSequence.value) return
    proposalValidation.value = {
      loading: false,
      error: '',
      errorCount: validation.diagnostics.filter((item) => item.severity === 'error').length,
      warningCount: validation.diagnostics.filter((item) => item.severity === 'warning').length,
    }
  } catch (e: unknown) {
    if (requestSequence !== proposalSequence.value) return
    proposalValidation.value = {
      loading: false,
      error: e instanceof Error ? e.message : String(e),
      errorCount: 0,
      warningCount: 0,
    }
  }
}

async function validateReviewSubset(): Promise<void> {
  const current = proposal.value
  if (!current) return
  const requestSequence = ++proposalSequence.value
  const nextText = applyAssistantHunks(currentTextForReview(), reviewHunks.value, ['accepted'])
  proposalValidation.value = { loading: true, error: '', errorCount: 0, warningCount: 0 }
  try {
    const validation = await requireData(syntaxApi.validate({ jianpu_text: nextText }))
    if (requestSequence !== proposalSequence.value) return
    proposalValidation.value = {
      loading: false,
      error: '',
      errorCount: validation.diagnostics.filter((item) => item.severity === 'error').length,
      warningCount: validation.diagnostics.filter((item) => item.severity === 'warning').length,
    }
  } catch (e: unknown) {
    if (requestSequence !== proposalSequence.value) return
    proposalValidation.value = {
      loading: false,
      error: e instanceof Error ? e.message : String(e),
      errorCount: 0,
      warningCount: 0,
    }
  }
}

function currentTextForReview(): string {
  return proposalCurrentText.value
}

function setHunkStatus(index: number, status: AssistantHunkStatus): void {
  const hunk = reviewHunks.value[index]
  if (!hunk) return
  hunk.status = status
  void validateReviewSubset()
}

function setAllHunks(status: AssistantHunkStatus): void {
  for (const hunk of reviewHunks.value) hunk.status = status
  void validateReviewSubset()
}

function applyTextToPage(
  batchId: string | null,
  pageIndex: number,
  text: string,
  dirty: boolean,
): void {
  if (batchId === null) {
    task.setAssistantJianpuText(text, dirty, currentAssistantJianpuText.value)
  } else {
    const nextBatchText = replaceJianpuSectionBody(
      task.currentBatchJianpuText,
      pageIndex,
      text,
      task.currentPage ?? {},
    )
    task.setAssistantJianpuText(nextBatchText, dirty, task.currentBatchJianpuText)
  }
  task.setBatchRenderPageFileIds([])
  task.setSvg('', [])
}

async function applyEditProposal(): Promise<void> {
  const current = proposal.value
  if (!current || !canApplyProposal.value) return
  const currentText = currentAssistantJianpuText.value
  const currentHash = await hashJianpuText(currentText)
  if (
    task.currentBatchId !== current.targetBatchId
    || (task.currentPage?.id ?? '') !== current.targetPageId
    || currentHash !== current.baseHash
  ) {
    proposalStale.value = true
    return
  }

  const acceptedText = applyAssistantHunks(currentText, reviewHunks.value, ['accepted'])
  const remainingTarget = applyAssistantHunks(
    currentText,
    reviewHunks.value,
    ['accepted', 'pending'],
  )
  if (acceptedText === currentText) return
  const beforeDirty = task.currentBatchId === null
    ? task.jianpuDirty
    : task.currentBatchJianpuDirty
  const beforeRenderIds = [...task.currentBatchRenderPageFileIds]
  const beforeSvg = task.currentPage?.svgFileId ?? ''
  const beforeSvgIds = [...(task.currentPage?.svgFileIds ?? [])]
  applyTextToPage(current.targetBatchId, current.targetPageIndex, acceptedText, true)
  const afterHash = await hashJianpuText(acceptedText)
  lastAppliedEdit.value = {
    batchId: current.targetBatchId,
    pageId: current.targetPageId,
    pageIndex: current.targetPageIndex,
    beforeText: currentText,
    afterText: acceptedText,
    afterHash,
    beforeDirty,
    beforeRenderIds,
    beforeSvg,
    beforeSvgIds,
  }

  if (remainingTarget === acceptedText) {
    proposalVisible.value = false
    proposalSequence.value += 1
    notification.success(t('components.aiAssistant.editApplied'))
    return
  }

  // Accepted hunks are now durable in the workspace. Rebuild only the remaining
  // pending work against that new baseline; rejected hunks are deliberately absent.
  proposal.value = {
    ...current,
    baseText: acceptedText,
    baseHash: afterHash,
    proposedText: remainingTarget,
  }
  proposalCurrentText.value = acceptedText
  reviewHunks.value = buildAssistantEditHunks(acceptedText, remainingTarget)
  proposalStale.value = false
  notification.success(t('components.aiAssistant.editAppliedRemaining'))
  await validateReviewSubset()
}

async function undoLastEdit(): Promise<void> {
  const snapshot = lastAppliedEdit.value
  if (!snapshot) return
  if (
    task.currentBatchId !== snapshot.batchId
    || (task.currentPage?.id ?? '') !== snapshot.pageId
    || await hashJianpuText(currentAssistantJianpuText.value) !== snapshot.afterHash
  ) {
    notification.warning(t('components.aiAssistant.undoStale'))
    return
  }
  applyTextToPage(snapshot.batchId, snapshot.pageIndex, snapshot.beforeText, snapshot.beforeDirty)
  task.setBatchRenderPageFileIds(snapshot.beforeRenderIds)
  task.setSvg(snapshot.beforeSvg, snapshot.beforeSvgIds)
  lastAppliedEdit.value = null
  notification.success(t('components.aiAssistant.editUndone'))
}

async function fixCurrentPage(): Promise<void> {
  draft.value = t('components.aiAssistant.fixCurrentPagePrompt')
  await send()
}

function editSelection(): void {
  draft.value = t('components.aiAssistant.editSelectionPrompt')
  nextTick(() => assistantInput.value?.focus())
}

async function send(): Promise<void> {
  const text = draft.value.trim()
  if (!text) return
  if (!settings.assistantApiKeySet) {
    settings.notifyApiKeyMissing('assistant')
    return
  }
  autoScrollEnabled.value = true
  try {
    const page = task.currentPage
    const pages = task.currentBatchPages
    const context = await buildAssistantContext({
      attached: includeCurrentJianpu.value,
      batchId: task.currentBatchId,
      batchText: task.currentBatchJianpuText,
      pageId: page?.id ?? '',
      pageIndex: Math.max(0, pages.indexOf(page)),
      pageName: page?.inputFileName ?? '',
      jianpuText: currentAssistantJianpuText.value,
      selection: task.editorSelection,
      diagnostics: syntax.visibleDiagnostics,
      locale: locale.value,
      originalFileId: page?.originalFileId,
      musicxmlFileId: page?.musicxmlFileId,
      renderFileId: page?.svgFileId,
    })
    draft.value = ''
    const completed = await assistant.send(text, context, showThinking.value)
    if (!completed) draft.value = text
  } catch (e: unknown) {
    draft.value = text
    const msg = e instanceof Error ? e.message : String(e)
    notification.error(msg)
  }
}

function stopSending(): void {
  assistant.abortStream()
}

async function deleteSession(sessionId: string): Promise<void> {
  try {
    await assistant.deleteSession(sessionId)
    notification.success(t('components.aiAssistant.deleted'))
  } catch (e: unknown) {
    notification.error(e instanceof Error ? e.message : String(e))
  }
}

function scrollToBottom(): void {
  const el = messageBody.value
  if (!el) return
  el.scrollTop = el.scrollHeight
}

async function loadOlderMessages(): Promise<void> {
  const element = messageBody.value
  const previousHeight = element?.scrollHeight ?? 0
  const previousTop = element?.scrollTop ?? 0
  await assistant.loadOlderMessages()
  await nextTick()
  if (element) element.scrollTop = element.scrollHeight - previousHeight + previousTop
}

function handleMessagesScroll(): void {
  const el = messageBody.value
  if (!el) return
  autoScrollEnabled.value = isNearBottom(el)
}

function isNearBottom(el: HTMLElement): boolean {
  return el.scrollHeight - el.scrollTop - el.clientHeight <= 48
}

</script>

<style scoped>
.ai-assistant {
  position: fixed;
  inset: 0;
  z-index: 30;
  pointer-events: none;
}

.ai-fab {
  position: fixed;
  width: 46px;
  height: 46px;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--bg-elevated);
  color: var(--accent);
  box-shadow: 0 10px 28px rgba(20, 27, 45, 0.18);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  touch-action: none;
  pointer-events: auto;
  transition: left 0.22s cubic-bezier(0.16, 1, 0.3, 1), top 0.22s cubic-bezier(0.16, 1, 0.3, 1), transform 0.15s ease, border-color 0.15s ease;
}

.ai-fab-active {
  position: absolute;
  top: 1px;
  right: 1px;
  width: 9px;
  height: 9px;
  border: 2px solid var(--bg-elevated);
  border-radius: 50%;
  background: var(--success, #18a058);
}

.ai-fab:hover {
  border-color: var(--accent);
  transform: translateY(-1px);
}

.ai-fab.dragging {
  transition: transform 0.15s ease, border-color 0.15s ease;
  transform: scale(0.98);
}

/* ── Transition animations ── */

.ai-fab.anim-fab-exit {
  animation: fab-exit 280ms cubic-bezier(0.2, 0, 0, 1) forwards;
}

.ai-fab.anim-fab-enter {
  animation: fab-enter 280ms cubic-bezier(0.2, 0, 0, 1) forwards;
}

.ai-panel.anim-panel-enter {
  animation: panel-enter 280ms cubic-bezier(0.2, 0, 0, 1) forwards;
}

.ai-panel.anim-panel-exit {
  animation: panel-exit 280ms cubic-bezier(0.2, 0, 0, 1) forwards;
}

@keyframes fab-exit {
  0% { opacity: 1; transform: scale(1); }
  100% { opacity: 0; transform: scale(0.4); }
}

@keyframes fab-enter {
  0% { opacity: 0; transform: scale(0.4); }
  100% { opacity: 1; transform: scale(1); }
}

@keyframes panel-enter {
  0% { opacity: 0; transform: scale(0.3); }
  100% { opacity: 1; transform: scale(1); }
}

@keyframes panel-exit {
  0% { opacity: 1; transform: scale(1); }
  100% { opacity: 0; transform: scale(0.3); }
}

.ai-panel {
  position: fixed;
  right: 24px;
  bottom: 48px;
  width: min(760px, calc(100vw - 96px));
  height: min(620px, calc(100vh - 116px));
  min-height: 420px;
  display: grid;
  grid-template-columns: 210px 1fr;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
  box-shadow: 0 18px 56px rgba(20, 27, 45, 0.22);
  overflow: hidden;
  pointer-events: auto;
}

.ai-sessions {
  min-width: 0;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
}

.ai-sessions.hidden {
  display: none;
}

.ai-panel.sessions-collapsed {
  grid-template-columns: 1fr;
}

.ai-sessions-head,
.ai-head {
  height: 42px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  cursor: grab;
  user-select: none;
}

.ai-head.grabbing {
  cursor: grabbing;
}

.ai-session-search {
  padding: 7px 8px;
  border-bottom: 1px solid var(--border);
}

.ai-session-clear {
  padding: 6px 8px;
  border-top: 1px solid var(--border);
  text-align: center;
}

.ai-session-clear button {
  border: 0;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
  font-size: 11px;
}

.ai-session-clear button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.ai-session-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 8px;
}

.ai-session-item {
  width: 100%;
  min-height: 32px;
  display: flex;
  align-items: center;
  gap: 6px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  padding: 6px 8px;
  cursor: pointer;
  text-align: left;
}

.ai-session-item:hover,
.ai-session-item.active {
  background: var(--accent-light);
  color: var(--text-primary);
}

.ai-session-item span {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}

.ai-session-delete {
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  border: 0;
  border-radius: 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
}

.ai-session-delete:hover {
  color: var(--danger);
  background: rgba(220, 38, 38, 0.08);
}

.ai-chat {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.ai-head-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ai-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.ai-think-master {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--text-tertiary);
  font-size: 12px;
  font-weight: 500;
  user-select: none;
}

.ai-think-master input {
  margin: 0;
  accent-color: var(--accent);
}

.ai-icon-btn {
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: var(--radius-sm);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
}

.ai-icon-btn:hover {
  color: var(--text-primary);
  background: var(--accent-light);
}

.ai-error {
  flex-shrink: 0;
  padding: 8px 12px;
  color: var(--error, #d03050);
  background: var(--error-light, rgba(208, 48, 80, 0.08));
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}

.ai-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ai-load-older {
  align-self: center;
  padding: 3px 8px;
  border: 0;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
  font-size: 11px;
}

.ai-center,
.ai-empty,
.ai-empty-small {
  color: var(--text-tertiary);
  font-size: 12px;
}

.ai-center,
.ai-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.ai-empty {
  flex-direction: column;
  gap: 8px;
}

.ai-empty-small {
  padding: 18px 4px;
  text-align: center;
}

.ai-message {
  max-width: 86%;
  border-radius: var(--radius-md);
  padding: 9px 11px;
  font-size: 13px;
  line-height: 1.55;
}

.ai-message.user {
  align-self: flex-end;
  color: #fff;
  background: var(--accent);
}

.ai-message.assistant {
  align-self: flex-start;
  color: var(--text-primary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
}

.ai-message-content {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.ai-md {
  white-space: normal;
}

:deep(.ai-md p) {
  margin: 0 0 8px;
}

:deep(.ai-md p:last-child) {
  margin-bottom: 0;
}

:deep(.ai-md h1),
:deep(.ai-md h2),
:deep(.ai-md h3) {
  margin: 10px 0 6px;
  font-weight: 650;
  line-height: 1.35;
}

:deep(.ai-md h1) { font-size: 16px; }
:deep(.ai-md h2) { font-size: 15px; }
:deep(.ai-md h3) { font-size: 14px; }

:deep(.ai-md code) {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 0.92em;
  background: rgba(127, 127, 127, 0.14);
  border-radius: 4px;
  padding: 1px 4px;
}

:deep(.ai-md pre) {
  margin: 8px 0;
  padding: 10px;
  border-radius: var(--radius-sm);
  background: #171a20;
  color: #e9ecef;
  overflow-x: auto;
}

:deep(.ai-md pre code) {
  padding: 0;
  background: transparent;
  color: inherit;
}

:deep(.ai-md ul),
:deep(.ai-md ol) {
  margin: 6px 0 8px;
  padding-left: 18px;
}

:deep(.ai-md li) {
  margin: 2px 0;
}

:deep(.ai-md a) {
  color: var(--accent);
  text-decoration: none;
}

:deep(.ai-md a:hover) {
  text-decoration: underline;
}

:deep(.ai-think) {
  margin: 0 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

:deep(.ai-think-toggle) {
  width: 100%;
  border: 0;
  background: transparent;
  cursor: pointer;
  user-select: none;
  padding: 7px 9px;
  color: var(--text-tertiary);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
}

:deep(.ai-think-toggle::before) {
  content: '▸';
  display: inline-block;
  margin-right: 6px;
  transition: transform 0.15s ease;
}

:deep(.ai-think.open .ai-think-toggle::before) {
  transform: rotate(90deg);
}

:deep(.ai-think-body) {
  padding: 0 9px 9px;
  color: var(--text-secondary);
  border-top: 1px dashed var(--border);
}

:deep(.ai-table) {
  margin: 8px 0;
  overflow-x: auto;
}

:deep(.ai-table table) {
  width: 100%;
  border-collapse: collapse;
  white-space: nowrap;
}

:deep(.ai-table th),
:deep(.ai-table td) {
  border: 1px solid var(--border);
  padding: 5px 7px;
  text-align: left;
}

.ai-message.pending {
  min-width: 56px;
}

.ai-typing {
  height: 18px;
  display: flex;
  align-items: center;
  gap: 4px;
}

.ai-typing span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--text-tertiary);
  animation: ai-bounce 1.2s infinite ease-in-out both;
}

.ai-typing span:nth-child(1) { animation-delay: -0.24s; }
.ai-typing span:nth-child(2) { animation-delay: -0.12s; }

.ai-run-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  padding: 6px 14px 0;
  color: var(--text-tertiary);
  font-size: 11px;
}

.ai-context-truncated {
  color: var(--warning, #d08000);
}

.ai-undo-edit {
  align-self: flex-start;
  margin: 6px 14px 0;
  padding: 0;
  border: 0;
  color: var(--accent);
  background: transparent;
  cursor: pointer;
  font-size: 11px;
}

.ai-compose {
  flex-shrink: 0;
  padding: 10px;
  border-top: 1px solid var(--border);
  background: var(--bg-elevated);
}

.ai-context {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  margin-bottom: 8px;
  color: var(--text-tertiary);
  font-size: 12px;
  user-select: none;
}

.ai-context span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-context input {
  margin: 0;
  accent-color: var(--accent);
}

.ai-agent-actions {
  display: flex;
  gap: 6px;
  padding: 0 0 7px;
}

.ai-agent-actions button {
  padding: 3px 8px;
  border: 1px solid var(--border);
  border-radius: 5px;
  color: var(--accent);
  background: var(--bg-surface);
  cursor: pointer;
  font-size: 11px;
}

.ai-agent-actions button:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.ai-capability-hint {
  margin: 0 0 7px;
  color: var(--text-tertiary);
  font-size: 10px;
  line-height: 1.5;
}

.ai-agent-activity {
  color: var(--accent);
}

.ai-input-row {
  display: grid;
  grid-template-columns: 1fr 34px;
  gap: 8px;
  align-items: end;
}

@keyframes ai-bounce {
  0%, 80%, 100% { transform: scale(0); opacity: 0.5; }
  40% { transform: scale(1); opacity: 1; }
}

@media (max-width: 760px) {
  .ai-assistant {
    inset: 0;
  }

  .ai-panel {
    right: 14px;
    bottom: 42px;
    width: calc(100vw - 28px);
    height: calc(100vh - 92px);
    min-height: 360px;
    grid-template-columns: 1fr;
  }

  .ai-sessions {
    position: absolute;
    width: min(260px, 82vw);
    inset: 0 auto 0 0;
    z-index: 1;
    box-shadow: 12px 0 24px rgba(20, 27, 45, 0.18);
  }
}
@media (prefers-reduced-motion: reduce) {
  .ai-fab,
  .ai-panel,
  .ai-typing span {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
</style>

.ai-proposal-modal {
  width: min(760px, calc(100vw - 48px));
}

.ai-edit-diff {
  max-height: 50vh;
  overflow: auto;
  margin-top: 12px;
  padding: 8px 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  font-family: var(--font-mono, monospace);
  font-size: 12px;
  line-height: 1.55;
}

.ai-diff-line {
  padding: 0 10px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.ai-diff-line span {
  display: inline-block;
  width: 18px;
}

.ai-diff-line.added {
  color: var(--success, #188038);
  background: rgba(24, 128, 56, 0.09);
}

.ai-diff-line.removed {
  color: var(--error, #d03050);
  background: rgba(208, 48, 80, 0.09);
}

.ai-diff-line.ellipsis {
  color: var(--text-tertiary);
  text-align: center;
}

.ai-proposal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
