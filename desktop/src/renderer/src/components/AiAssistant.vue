<template>
  <div class="ai-assistant">
    <button
      v-show="showFab"
      :class="['ai-fab', { dragging: isFabDragging }, animationClass('fab')]"
      :style="fabStyle"
      type="button"
      :title="t('components.aiAssistant.assistant')"
      @pointerdown="handleFabPointerDown"
      @pointermove="handleFabPointerMove"
      @pointerup="handleFabPointerUp"
      @pointercancel="handleFabPointerCancel"
    >
      <n-icon size="22">
        <ChatbubbleEllipsesOutline />
      </n-icon>
    </button>

    <div
      v-if="showPanel"
      :class="['ai-panel', { 'sessions-collapsed': !sessionsOpen }, animationClass('panel')]"
      :style="panelAnimStyle"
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
        <div class="ai-session-list">
          <div
            v-for="session in assistant.sessions"
            :key="session.id"
            :class="['ai-session-item', { active: session.id === assistant.currentSessionId }]"
            role="button"
            tabindex="0"
            @click="assistant.selectSession(session.id)"
            @keydown.enter.prevent="assistant.selectSession(session.id)"
          >
            <span>{{ session.title }}</span>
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
            v-if="!assistant.sessions.length && !assistant.loading"
            class="ai-empty-small"
          >
            {{ t('components.aiAssistant.emptyConversations') }}
          </div>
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
                v-model="requestThinking"
                type="checkbox"
              >
              <span>{{ t('components.aiAssistant.thinking') }}</span>
            </label>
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
          ref="messageBody"
          class="ai-messages"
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
          <div
            v-for="message in displayedMessages"
            v-else
            :key="message.renderKey"
            :class="['ai-message', message.role, { pending: message.pending }]"
            :data-message-id="message.id"
          >
            <div
              v-if="message.pending"
              class="ai-typing"
            >
              <span /><span /><span />
            </div>
            <div
              v-else-if="message.role === 'assistant'"
              class="ai-message-content ai-md"
            >
              <div
                v-if="message.thinking"
                class="ai-think"
                :class="{ open: openThinkKeys.has(message.renderKey) }"
              >
                <button
                  class="ai-think-toggle"
                  type="button"
                  :aria-expanded="openThinkKeys.has(message.renderKey)"
                  :aria-controls="'ai-think-' + message.renderKey"
                  @click="toggleThinking(message.renderKey)"
                >
                  {{ t(openThinkKeys.has(message.renderKey) ? 'components.aiAssistant.thinkCollapse' : 'components.aiAssistant.thinkExpand') }}
                </button>
                <div
                  class="ai-think-reveal"
                  :inert="!openThinkKeys.has(message.renderKey)"
                >
                  <div
                    v-follow-thinking="message.id < 0"
                    :id="'ai-think-' + message.renderKey"
                    class="ai-think-body"
                    tabindex="0"
                    role="region"
                    :aria-label="t('components.aiAssistant.thinking')"
                    @scroll.passive="handleThinkingScroll"
                    @wheel.passive="handleThinkingWheel"
                  >
                    <assistant-markdown :source="message.thinking" />
                  </div>
                </div>
              </div>
              <assistant-markdown :source="message.answer" />
            </div>
            <div
              v-else
              class="ai-message-content"
            >
              {{ message.content }}
            </div>
          </div>
        </div>

        <div class="ai-compose">
          <label class="ai-context">
            <input
              v-model="includeCurrentJianpu"
              type="checkbox"
            >
            <span :title="includeJianpuLabel">{{ includeJianpuLabel }}</span>
          </label>
          <div class="ai-input-row">
            <n-input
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
    </div>
  </div>
</template>

<script setup lang="ts">
import AssistantMarkdown from './AssistantMarkdown.vue'
import { computed, ref } from 'vue'
import type { ObjectDirective } from 'vue'
import { NButton, NIcon, NInput, NPopconfirm, NSpin, useMessage } from 'naive-ui'
import { useAssistantStore } from '../stores/assistant'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { parseJianpuPageSections } from '../utils/jianpuPageSections'
import { t } from '../i18n'
import { AddOutline, ChatbubbleEllipsesOutline, CloseOutline, SendOutline, TimeOutline, TrashOutline } from '@vicons/ionicons5'
import { useAssistantWindow } from '../composables/useAssistantWindow'


const props = withDefaults(defineProps<{ workspaceActive?: boolean }>(), {
  workspaceActive: true,
})
const assistant = useAssistantStore()
const task = useWorkspaceStore()
const settings = useSettingsStore()
const notification = useMessage()
const sessionsOpen = ref(true)
const draft = ref('')
const includeCurrentJianpu = ref(true)
const includeJianpuLabel = computed(() => {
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
const requestThinking = ref(true)
const openThinkKeys = ref(new Set<number>())
const {
  open, isFabDragging, isPanelDragging, panelHead, fabStyle, showPanel, showFab,
  panelAnimStyle, animationClass, closePanel, handleFabPointerDown,
  handleFabPointerMove, handleFabPointerUp, handleFabPointerCancel,
  handlePanelPointerDown, handlePanelPointerMove, handlePanelPointerUp,
  handlePanelPointerCancel,
} = useAssistantWindow({ openThinkKeys, autoScrollEnabled, scrollToBottom, props })

const pausedThinkingScroll = new WeakSet<HTMLElement>()
const pendingThinkingWheel = new WeakMap<HTMLElement, number>()
const vFollowThinking: ObjectDirective<HTMLElement, boolean> = {
  mounted(el, { value }) {
    if (value) followThinkingOutput(el)
  },
  beforeUpdate(el, { value, oldValue }) {
    // Read the scroll position before new content changes the bottom boundary.
    if (value || oldValue) syncThinkingScroll(el)
  },
  updated(el, { value, oldValue }) {
    if (value || oldValue) followThinkingOutput(el)
  },
}
const displayedMessages = computed(() => assistant.messages.map((message) => {
  const content = message.role === 'assistant'
    ? splitAssistantMessage(message.content, message.id < 0)
    : { thinking: '', answer: '' }
  return {
    ...message,
    ...content,
    renderKey: assistant.messageKey(message.id),
    pending: message.role === 'assistant' &&
      message.id < 0 &&
      assistant.sending &&
      message.session_id === assistant.currentSessionId &&
      !content.thinking &&
      !content.answer.trim(),
  }
}))

async function send(): Promise<void> {
  const text = draft.value.trim()
  if (!text || assistant.sending) return
  if (!settings.assistantApiKeySet) {
    settings.notifyApiKeyMissing('assistant')
    return
  }
  try {
    let score: string | undefined
    let pageNumber: number | undefined
    if (includeCurrentJianpu.value) {
      score = task.currentBatchJianpuText
      const pages = task.currentBatchPages
      const selected = task.currentPage
      const index = selected ? pages.indexOf(selected) : -1
      if (score.trim() && pages.length > 1 && index < 0) {
        throw new Error(t('components.aiAssistant.attachPageUnavailable'))
      }
      if (score.trim() && index >= 0) {
        const sections = parseJianpuPageSections(score)
        if (sections[0].markerLine) {
          if (!sections[index] || sections.some((section, order) => section.pageIndex !== order)) {
            throw new Error(t('components.aiAssistant.attachPageUnavailable'))
          }
          pageNumber = index + 1
        } else if (pages.length > 1) {
          throw new Error(t('components.aiAssistant.attachPageUnavailable'))
        }
      }
    }
    draft.value = ''
    autoScrollEnabled.value = true
    const pendingReply = assistant.send(
      text,
      score,
      requestThinking.value,
      pageNumber,
    )
    // The store inserts the temporary reply before waiting for its first chunk.
    const reply = assistant.messages.at(-1)
    if (props.workspaceActive && open.value && reply?.role === 'assistant' && reply.id < 0) {
      openThinkKeys.value.add(assistant.messageKey(reply.id))
    }
    await pendingReply
  } catch (e: unknown) {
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

function handleMessagesScroll(): void {
  const el = messageBody.value
  if (!el) return
  autoScrollEnabled.value = isNearBottom(el)
}

function toggleThinking(key: number): void {
  if (openThinkKeys.value.has(key)) openThinkKeys.value.delete(key)
  else openThinkKeys.value.add(key)
}

function followThinkingOutput(el: HTMLElement): void {
  if (el.clientHeight && !pausedThinkingScroll.has(el)) {
    el.scrollTop = el.scrollHeight
  }
}

function handleThinkingScroll(event: Event): void {
  syncThinkingScroll(event.currentTarget as HTMLElement)
}

function syncThinkingScroll(el: HTMLElement): void {
  if (!el.clientHeight || pendingThinkingWheel.get(el) === el.scrollTop) return
  pendingThinkingWheel.delete(el)
  if (isNearBottom(el, 1)) {
    pausedThinkingScroll.delete(el)
  } else {
    pausedThinkingScroll.add(el)
  }
}

function handleThinkingWheel(event: globalThis.WheelEvent): void {
  if (event.ctrlKey || event.shiftKey) return
  const el = event.currentTarget as HTMLElement
  if (event.deltaY < 0 && el.scrollTop > 0) {
    // A wheel gesture can arrive before the browser applies its scroll.
    pendingThinkingWheel.set(el, el.scrollTop)
    pausedThinkingScroll.add(el)
  } else if (event.deltaY > 0) {
    pendingThinkingWheel.delete(el)
    syncThinkingScroll(el)
  }
}

function isNearBottom(el: HTMLElement, tolerance = 48): boolean {
  return el.scrollHeight - el.scrollTop - el.clientHeight <= tolerance
}

function splitAssistantMessage(text: string, streaming: boolean): { thinking: string; answer: string } {
  const thinking: string[] = []
  const answer: string[] = []
  let cursor = 0
  for (const match of text.matchAll(/<think>([\s\S]*?)(<\/think>(?:\r?\n\r?\n)?|$)/gi)) {
    answer.push(text.slice(cursor, match.index))
    const content = match[1]
    const segment = streaming && !match[2] ? stripPartialTag(content, '</think>') : content
    if (segment.trim()) thinking.push(segment)
    cursor = match.index + match[0].length
  }
  const tail = text.slice(cursor)
  answer.push(streaming ? stripPartialTag(tail, '<think>') : tail)
  return { thinking: thinking.join('\n\n'), answer: answer.join('') }
}

function stripPartialTag(text: string, tag: string): string {
  for (let length = tag.length - 1; length > 0; length--) {
    if (text.slice(-length).toLowerCase() === tag.slice(0, length)) {
      return text.slice(0, -length)
    }
  }
  return text
}

</script>

<style scoped src="../styles/AiAssistant.css"></style>
