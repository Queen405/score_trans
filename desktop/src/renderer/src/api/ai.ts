import { readServerEvents, type ServerEvent } from './sse'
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
  AiChatSession,
  AiTranscribeRequest,
  TaskSubmitResponse,
} from '../models/types'
import { t } from '../i18n'

interface ChatStreamHandlers {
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

  deleteChatSession(sessionId: string): Promise<ApiResult<{ ok: boolean }>> {
    return apiFetch(`/ai/chat/sessions/${sessionId}`, { method: 'DELETE' })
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

      await readServerEvents<Record<string, unknown>>(response.body, signal, frame => {
        handleChatEvent(frame, handlers)
      })
      return apiSuccess(undefined)
    } catch (error) {
      if (signal?.aborted) return apiSuccess(undefined)
      return apiFailure(error)
    }
  },
}

function handleChatEvent(parsed: ServerEvent<Record<string, unknown>>, handlers: ChatStreamHandlers): void {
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
    handlers.onDone?.(parsed.data as AiChatResponse)
    return
  }
  if (parsed.event === 'error') {
    const error = typeof parsed.data.error === 'string' ? parsed.data.error : t('runtime.api.aiInterrupted')
    throw new ApiError(error)
  }
}
