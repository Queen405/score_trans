import {
  ApiError,
  authenticatedFetch,
  apiFailure,
  apiFetch,
  apiSuccess,
  BASE_URL,
  type ApiResult,
} from './client'
import type {
  AiChatMessage,
  AiChatRequest,
  AiChatResponse,
  AiChatRun,
  AiChatSession,
  AiTranscribeRequest,
  TaskSubmitResponse,
} from '../models/types'
import { t } from '../i18n'

export interface AiAgentActivity {
  phase: 'repairing'
  round: number
  error_count: number
}

interface ChatStreamHandlers {
  onRun?: (run: AiChatRun) => void
  onActivity?: (activity: AiAgentActivity) => void
  onReplace?: (content: string) => void
  onSession?: (sessionId: string) => void
  onDelta?: (content: string) => void
  onDone?: (response: AiChatResponse) => void
}

export const aiApi = {
  transcribe(req: AiTranscribeRequest): Promise<ApiResult<TaskSubmitResponse>> {
    return apiFetch('/ai/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  listChatSessions(): Promise<ApiResult<AiChatSession[]>> {
    return apiFetch('/ai/chat/sessions')
  },

  createChatSession(title?: string): Promise<ApiResult<AiChatSession>> {
    return apiFetch('/ai/chat/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    })
  },

  getChatMessages(sessionId: string): Promise<ApiResult<AiChatMessage[]>> {
    return apiFetch(`/ai/chat/sessions/${sessionId}/messages`)
  },

  getChatMessagePage(
    sessionId: string,
    beforeId?: number,
    limit = 100,
  ): Promise<ApiResult<{ messages: AiChatMessage[]; has_more: boolean }>> {
    const params = new URLSearchParams({ limit: String(limit) })
    if (beforeId !== undefined) params.set('before_id', String(beforeId))
    return apiFetch(`/ai/chat/sessions/${sessionId}/messages/page?${params.toString()}`)
  },

  deleteChatSession(sessionId: string): Promise<ApiResult<{ ok: boolean }>> {
    return apiFetch(`/ai/chat/sessions/${sessionId}`, { method: 'DELETE' })
  },

  renameChatSession(sessionId: string, title: string): Promise<ApiResult<AiChatSession>> {
    return apiFetch(`/ai/chat/sessions/${sessionId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    })
  },

  deleteAllChatSessions(): Promise<ApiResult<{ deleted: number }>> {
    return apiFetch('/ai/chat/sessions', { method: 'DELETE' })
  },

  listChatRuns(sessionId?: string, activeOnly = false): Promise<ApiResult<AiChatRun[]>> {
    const params = new URLSearchParams()
    if (sessionId) params.set('session_id', sessionId)
    if (activeOnly) params.set('active_only', 'true')
    const query = params.size ? `?${params.toString()}` : ''
    return apiFetch(`/ai/chat/runs${query}`)
  },

  getChatRun(runId: string): Promise<ApiResult<AiChatRun>> {
    return apiFetch(`/ai/chat/runs/${runId}`)
  },

  cancelChatRun(runId: string): Promise<ApiResult<AiChatRun>> {
    return apiFetch(`/ai/chat/runs/${runId}/cancel`, { method: 'POST' })
  },

  chat(req: AiChatRequest): Promise<ApiResult<AiChatResponse>> {
    return apiFetch('/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  async streamChat(
    req: AiChatRequest,
    handlers: ChatStreamHandlers,
    signal?: AbortSignal,
  ): Promise<ApiResult<void>> {
    try {
      const response = await authenticatedFetch(`${BASE_URL()}/ai/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(req),
        signal,
      })

      if (!response.ok) {
        const payload = await response.json().catch(() => ({} as Record<string, unknown>))
        const rawMessage = payload.error ?? payload.detail
        throw new ApiError(typeof rawMessage === 'string' ? rawMessage : `HTTP ${response.status}`)
      }
      if (!response.body) throw new ApiError(t('runtime.api.streamUnsupported'))

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let completed = false
      const streamHandlers: ChatStreamHandlers = {
        ...handlers,
        onDone(response) {
          completed = true
          handlers.onDone?.(response)
        },
      }

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        if (signal?.aborted) {
          await reader.cancel()
          break
        }
        buffer += decoder.decode(value, { stream: true })
        const blocks = buffer.split(/\r?\n\r?\n/)
        buffer = blocks.pop() ?? ''
        for (const block of blocks) {
          handleSseBlock(block, streamHandlers)
        }
      }
      buffer += decoder.decode()
      if (!signal?.aborted && buffer.trim()) handleSseBlock(buffer, streamHandlers)
      if (!signal?.aborted && !completed) {
        throw new ApiError(t('runtime.api.aiInterrupted'))
      }
      return apiSuccess(undefined)
    } catch (error) {
      if (signal?.aborted) return apiSuccess(undefined)
      return apiFailure(error)
    }
  },
}

function handleSseBlock(block: string, handlers: ChatStreamHandlers): void {
  const parsed = parseSseBlock(block)
  if (!parsed) return
  if (parsed.event === 'run') {
    if (parsed.data.run && typeof parsed.data.run === 'object') {
      handlers.onRun?.(parsed.data.run as AiChatRun)
    }
    return
  }
  if (parsed.event === 'status' && parsed.data.phase === 'repairing') {
    handlers.onActivity?.({
      phase: 'repairing',
      round: Number(parsed.data.round) || 0,
      error_count: Number(parsed.data.error_count) || 0,
    })
    return
  }
  if (parsed.event === 'replace') {
    handlers.onReplace?.(typeof parsed.data.content === 'string' ? parsed.data.content : '')
    return
  }
  if (parsed.event === 'session') {
    const sessionId = typeof parsed.data.session_id === 'string' ? parsed.data.session_id : ''
    if (sessionId) handlers.onSession?.(sessionId)
    return
  }
  if (parsed.event === 'delta') {
    const content = typeof parsed.data.content === 'string' ? parsed.data.content : ''
    if (content) handlers.onDelta?.(content)
    return
  }
  if (parsed.event === 'done') {
    if (
      typeof parsed.data.session_id !== 'string'
      || !parsed.data.session_id
      || !Array.isArray(parsed.data.messages)
    ) {
      throw new ApiError(t('runtime.api.aiInterrupted'))
    }
    handlers.onDone?.(parsed.data as AiChatResponse)
    return
  }
  if (parsed.event === 'error') {
    const error = typeof parsed.data.error === 'string' ? parsed.data.error : t('runtime.api.aiInterrupted')
    throw new ApiError(error)
  }
}

function parseSseBlock(block: string): { event: string; data: Record<string, unknown> } | null {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
  }
  if (!dataLines.length) return null
  try {
    return { event, data: JSON.parse(dataLines.join('\n')) as Record<string, unknown> }
  } catch {
    return null
  }
}
