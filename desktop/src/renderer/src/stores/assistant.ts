import { requireData } from '../api/client'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { aiApi, type AiAgentActivity } from '../api/ai'
import type { AiChatMessage, AiChatRun, AiChatSession, AiWorkbenchContext } from '../models/types'

interface RecoveredMessageIds {
  runId: string
  userId: number
  assistantId: number
}

interface ConversationState {
  messages: AiChatMessage[]
  sending: boolean
  activeRun: AiChatRun | null
  error: string
  recoveredMessageIds: RecoveredMessageIds | null
  hasMoreMessages: boolean
  loadingMore: boolean
  activity: AiAgentActivity | null
}

interface RunPollState {
  sequence: number
  timer: ReturnType<typeof setInterval> | null
  inFlight: boolean
}

export const useAssistantStore = defineStore('assistant', () => {
  const sessions = ref<AiChatSession[]>([])
  const currentSessionId = ref('')
  const loading = ref(false)
  const conversations = ref<Record<string, ConversationState>>({})
  const controllers = new Map<string, AbortController>()
  const runPolls = new Map<string, RunPollState>()
  let selectionSequence = 0
  let sessionListSequence = 0
  let temporaryIdSequence = -1

  function stateFor(sessionId: string): ConversationState {
    if (!conversations.value[sessionId]) {
      conversations.value[sessionId] = {
        messages: [],
        sending: false,
        activeRun: null,
        error: '',
        recoveredMessageIds: null,
        hasMoreMessages: false,
        loadingMore: false,
        activity: null,
      }
    }
    return conversations.value[sessionId]
  }

  const currentState = (): ConversationState => stateFor(currentSessionId.value)
  const messages = computed(() => currentState().messages)
  const sending = computed(() => currentState().sending)
  const error = computed(() => currentState().error)
  const activeRun = computed(() => currentState().activeRun)
  const hasMoreMessages = computed(() => currentState().hasMoreMessages)
  const loadingMoreMessages = computed(() => currentState().loadingMore)
  const activity = computed(() => currentState().activity)
  const streamSessionId = computed(() => (
    isRunActive(currentState().activeRun) ? currentSessionId.value : ''
  ))
  const hasActiveGenerations = computed(() => (
    Object.values(conversations.value).some(
      (state) => state.sending || isRunActive(state.activeRun),
    )
  ))

  function isRunActive(
    run: AiChatRun | null,
  ): run is AiChatRun & { status: 'streaming' | 'cancel_requested' } {
    return run?.status === 'streaming' || run?.status === 'cancel_requested'
  }

  function nextTemporaryId(): number {
    const value = temporaryIdSequence
    temporaryIdSequence -= 2
    return value
  }

  function mergeMessagePage(
    state: ConversationState,
    page: { messages: AiChatMessage[]; has_more: boolean },
  ): void {
    // A completed stream returns only the latest page. Keep older messages that
    // the user already loaded instead of making the conversation appear shorter.
    const messages = new Map<number, AiChatMessage>()
    for (const item of state.messages) {
      if (item.id > 0) messages.set(item.id, item)
    }
    for (const item of page.messages) messages.set(item.id, item)
    state.messages = [...messages.values()].sort((left, right) => left.id - right.id)
    state.hasMoreMessages = page.has_more || state.messages.length > page.messages.length
  }

  function stopRunPolling(runId: string): void {
    const poll = runPolls.get(runId)
    if (!poll) return
    poll.sequence += 1
    if (poll.timer !== null) clearInterval(poll.timer)
    runPolls.delete(runId)
  }

  function showRecoveredRun(run: AiChatRun): void {
    const state = stateFor(run.session_id)
    if (!state.recoveredMessageIds || state.recoveredMessageIds.runId !== run.id) {
      const userId = nextTemporaryId()
      const assistantId = userId - 1
      state.recoveredMessageIds = { runId: run.id, userId, assistantId }
      state.messages.push({
        id: userId,
        session_id: run.session_id,
        role: 'user',
        content: run.user_content,
        created_at: run.created_at,
      })
      state.messages.push({
        id: assistantId,
        session_id: run.session_id,
        role: 'assistant',
        content: run.assistant_content,
        created_at: run.updated_at,
      })
      return
    }
    const target = state.messages.find(
      (item) => item.id === state.recoveredMessageIds?.assistantId,
    )
    if (target) {
      Object.assign(target, {
        content: run.assistant_content,
        created_at: run.updated_at,
      })
    }
  }

  async function refreshSessions(): Promise<void> {
    const requestSequence = ++sessionListSequence
    const loaded = await requireData(aiApi.listChatSessions())
    if (requestSequence === sessionListSequence) sessions.value = loaded
  }

  async function pollRun(runId: string, requestSequence: number): Promise<void> {
    const poll = runPolls.get(runId)
    if (!poll || requestSequence !== poll.sequence) return
    try {
      const run = await requireData(aiApi.getChatRun(runId))
      if (requestSequence !== poll.sequence) return
      const state = stateFor(run.session_id)
      state.activeRun = run
      if (isRunActive(run)) {
        showRecoveredRun(run)
        return
      }

      stopRunPolling(runId)
      state.sending = false
      if (run.status === 'failed' || run.status === 'interrupted') {
        showRecoveredRun(run)
        state.error = run.error || 'AI 生成中断'
      } else {
        const page = await requireData(aiApi.getChatMessagePage(run.session_id))
        mergeMessagePage(state, page)
        state.recoveredMessageIds = null
        state.error = ''
      }
      await refreshSessions()
    } catch (e: unknown) {
      if (requestSequence === poll.sequence) {
        const owner = Object.values(conversations.value).find(
          (state) => state.activeRun?.id === runId,
        ) ?? currentState()
        owner.error = e instanceof Error ? e.message : String(e)
      }
    }
  }

  function queueRunPoll(runId: string, requestSequence: number): void {
    const poll = runPolls.get(runId)
    if (!poll || poll.inFlight) return
    poll.inFlight = true
    void pollRun(runId, requestSequence).finally(() => {
      poll.inFlight = false
    })
  }

  function startRunPolling(runId: string): void {
    if (runPolls.has(runId)) return
    const poll: RunPollState = { sequence: 1, timer: null, inFlight: false }
    runPolls.set(runId, poll)
    queueRunPoll(runId, poll.sequence)
    poll.timer = setInterval(() => queueRunPoll(runId, poll.sequence), 1000)
  }

  async function recoverSessionRuns(sessionId: string): Promise<void> {
    const state = stateFor(sessionId)
    try {
      const runs = await requireData(aiApi.listChatRuns(sessionId))
      if (!runs.length) return
      const latest = runs[0]
      state.activeRun = latest
      if (isRunActive(latest)) {
        state.sending = true
        showRecoveredRun(latest)
        startRunPolling(latest.id)
      } else if (latest.status === 'failed' || latest.status === 'interrupted') {
        showRecoveredRun(latest)
        state.error = latest.error || 'AI 生成中断'
      }
    } catch (e: unknown) {
      state.error = e instanceof Error ? e.message : String(e)
    }
  }

  async function loadSessions(): Promise<void> {
    loading.value = true
    currentState().error = ''
    try {
      await refreshSessions()
      if (!currentSessionId.value && sessions.value.length) {
        await selectSession(sessions.value[0].id)
      }
    } catch (e: unknown) {
      currentState().error = e instanceof Error ? e.message : String(e)
    } finally {
      loading.value = false
    }
  }

  async function selectSession(sessionId: string): Promise<void> {
    const requestSequence = ++selectionSequence
    currentSessionId.value = sessionId
    const state = stateFor(sessionId)
    state.error = ''
    if (state.sending) return

    loading.value = true
    try {
      const loaded = await requireData(aiApi.getChatMessagePage(sessionId))
      if (requestSequence !== selectionSequence || currentSessionId.value !== sessionId) return
      state.messages = loaded.messages
      state.hasMoreMessages = loaded.has_more
      state.recoveredMessageIds = null
      await recoverSessionRuns(sessionId)
    } catch (e: unknown) {
      if (requestSequence !== selectionSequence) return
      state.error = e instanceof Error ? e.message : String(e)
      if (currentSessionId.value === sessionId) state.messages = []
    } finally {
      if (requestSequence === selectionSequence) loading.value = false
    }
  }

  async function createSession(): Promise<void> {
    ++sessionListSequence
    const requestSequence = ++selectionSequence
    loading.value = true
    currentState().error = ''
    try {
      const session = await requireData(aiApi.createChatSession())
      sessions.value = [session, ...sessions.value.filter((item) => item.id !== session.id)]
      if (requestSequence !== selectionSequence) return
      currentSessionId.value = session.id
      stateFor(session.id).messages = []
    } catch (e: unknown) {
      if (requestSequence === selectionSequence) {
        currentState().error = e instanceof Error ? e.message : String(e)
      }
    } finally {
      if (requestSequence === selectionSequence) loading.value = false
    }
  }

  async function renameSession(sessionId: string, title: string): Promise<void> {
    const state = stateFor(sessionId)
    state.error = ''
    try {
      const renamed = await requireData(aiApi.renameChatSession(sessionId, title))
      sessions.value = sessions.value.map(
        (session) => session.id === sessionId ? renamed : session,
      )
    } catch (e: unknown) {
      state.error = e instanceof Error ? e.message : String(e)
      throw e
    }
  }

  async function clearSessions(): Promise<void> {
    if (hasActiveGenerations.value) throw new Error('仍有 AI 生成任务')
    try {
      await requireData(aiApi.deleteAllChatSessions())
      sessions.value = []
      currentSessionId.value = ''
      conversations.value = {}
    } catch (e: unknown) {
      currentState().error = e instanceof Error ? e.message : String(e)
      throw e
    }
  }

  async function stopSessionGeneration(sessionId: string): Promise<void> {
    const state = stateFor(sessionId)
    const run = state.activeRun
    if (isRunActive(run) && run) {
      startRunPolling(run.id)
      const cancelled = await requireData(aiApi.cancelChatRun(run.id))
      if (isRunActive(state.activeRun)) state.activeRun = cancelled
    }
    const controller = controllers.get(sessionId)
    if (controller) {
      controller.abort()
      controllers.delete(sessionId)
    }
  }

  async function stopGeneration(): Promise<void> {
    await stopSessionGeneration(currentSessionId.value)
  }

  async function stopAllGenerations(): Promise<void> {
    const sessionIds = Object.entries(conversations.value)
      .filter(([, state]) => state.sending || isRunActive(state.activeRun))
      .map(([sessionId]) => sessionId)
    await Promise.all(sessionIds.map((sessionId) => stopSessionGeneration(sessionId)))
  }

  function abortStream(): void {
    void stopGeneration().catch((e: unknown) => {
      currentState().error = e instanceof Error ? e.message : String(e)
    })
  }

  async function deleteSession(sessionId: string): Promise<void> {
    ++sessionListSequence
    ++selectionSequence
    const state = stateFor(sessionId)
    state.error = ''
    if (state.sending || isRunActive(state.activeRun)) {
      await stopSessionGeneration(sessionId)
      if (state.activeRun) stopRunPolling(state.activeRun.id)
      state.sending = false
    }

    loading.value = true
    try {
      await requireData(aiApi.deleteChatSession(sessionId))
      sessions.value = sessions.value.filter((session) => session.id !== sessionId)
      controllers.delete(sessionId)
      delete conversations.value[sessionId]
      if (currentSessionId.value === sessionId) {
        currentSessionId.value = ''
        if (sessions.value.length) await selectSession(sessions.value[0].id)
      }
    } catch (e: unknown) {
      state.error = e instanceof Error ? e.message : String(e)
      throw e
    } finally {
      loading.value = false
    }
  }

  function moveConversation(
    previousId: string,
    nextId: string,
    state: ConversationState,
    controller: AbortController,
  ): void {
    if (previousId === nextId) return
    if (conversations.value[previousId] === state) delete conversations.value[previousId]
    conversations.value[nextId] = state
    controllers.delete(previousId)
    controllers.set(nextId, controller)
    if (currentSessionId.value === previousId) currentSessionId.value = nextId
  }

  async function loadOlderMessages(): Promise<void> {
    const sessionId = currentSessionId.value
    const state = stateFor(sessionId)
    const firstId = state.messages.find((item) => item.id > 0)?.id
    if (!firstId || state.loadingMore || !state.hasMoreMessages) return
    state.loadingMore = true
    try {
      const page = await requireData(
        aiApi.getChatMessagePage(sessionId, firstId, 100),
      )
      if (currentSessionId.value !== sessionId) return
      state.messages = [...page.messages, ...state.messages]
      state.hasMoreMessages = page.has_more
    } catch (e: unknown) {
      state.error = e instanceof Error ? e.message : String(e)
    } finally {
      state.loadingMore = false
    }
  }

  /** Return true only after a complete stream and session-list refresh. */
  async function send(
    message: string,
    context?: AiWorkbenchContext,
    enableThinking?: boolean,
  ): Promise<boolean> {
    const text = message.trim()
    const requestedSessionId = currentSessionId.value
    const state = stateFor(requestedSessionId)
    if (!text || state.sending) return false

    ++selectionSequence
    state.sending = true
    state.activeRun = null
    state.activity = null
    state.recoveredMessageIds = null
    state.error = ''
    const tempId = nextTemporaryId()
    const tempAssistantId = tempId - 1
    state.messages.push({
      id: tempId,
      session_id: requestedSessionId,
      role: 'user',
      content: text,
      created_at: '',
    })
    state.messages.push({
      id: tempAssistantId,
      session_id: requestedSessionId,
      role: 'assistant',
      content: '',
      created_at: '',
    })
    const controller = new AbortController()
    controllers.set(requestedSessionId, controller)
    let streamId = requestedSessionId

    const dropPendingMessages = (): void => {
      state.messages = state.messages.filter(
        (item) => item.id !== tempId && item.id !== tempAssistantId,
      )
    }

    try {
      await requireData(aiApi.streamChat(
        {
          message: text,
          session_id: requestedSessionId || undefined,
          context,
          enable_thinking: enableThinking,
          client_request_id: crypto.randomUUID(),
        },
        {
          onRun(run) {
            state.activeRun = run
            if (!isRunActive(run)) stopRunPolling(run.id)
          },
          onActivity(activity) {
            state.activity = activity
          },
          onReplace(content) {
            const target = state.messages.find((item) => item.id === tempAssistantId)
            if (target) Object.assign(target, { content })
          },
          onSession(sessionId) {
            if (controller.signal.aborted) return
            moveConversation(streamId, sessionId, state, controller)
            streamId = sessionId
            for (const item of state.messages) {
              if (item.id < 0) item.session_id = sessionId
            }
          },
          onDelta(content) {
            if (controller.signal.aborted) return
            const target = state.messages.find((item) => item.id === tempAssistantId)
            if (target) {
              Object.assign(target, { content: target.content + content })
            }
          },
          onDone(response) {
            if (controller.signal.aborted) return
            if (response.run) state.activeRun = response.run
            if (response.run) stopRunPolling(response.run.id)
            state.activity = null
            mergeMessagePage(state, {
              messages: response.messages,
              has_more: response.messages.length >= 100,
            })
          },
        },
        controller.signal,
      ))
      if (controller.signal.aborted) {
        dropPendingMessages()
        return false
      }
      await refreshSessions()
      return true
    } catch (e: unknown) {
      if (controller.signal.aborted) {
        dropPendingMessages()
        return false
      }

      state.error = e instanceof Error ? e.message : String(e)
      dropPendingMessages()
      if (streamId) {
        try {
          const page = await requireData(aiApi.getChatMessagePage(streamId))
          mergeMessagePage(state, page)
          if (state.activeRun) showRecoveredRun(state.activeRun)
        } catch {
          // Keep the original stream error visible.
        }
      }
      const interruptedRun = state.activeRun as AiChatRun | null
      if (interruptedRun?.status === 'streaming' || interruptedRun?.status === 'cancel_requested') {
        startRunPolling(interruptedRun.id)
      }
      throw e
    } finally {
      if (controllers.get(streamId) === controller) controllers.delete(streamId)
      state.sending = isRunActive(state.activeRun)
      if (!state.sending) state.activity = null
    }
  }

  return {
    sessions,
    messages,
    currentSessionId,
    streamSessionId,
    loading,
    sending,
    error,
    activeRun,
    hasActiveGenerations,
    hasMoreMessages,
    loadingMoreMessages,
    activity,
    loadSessions,
    selectSession,
    createSession,
    renameSession,
    clearSessions,
    deleteSession,
    loadOlderMessages,
    send,
    stopGeneration,
    stopAllGenerations,
    abortStream,
  }
})
