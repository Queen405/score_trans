import { consumeStream, type ServerEvent } from './sse'
import {
  ApiError,
  apiErrorFromResponse,
  authenticatedFetch,
  toApiResult,
  apiFetch,
  apiSuccess,
  getBaseURL,
  type ApiResult,
} from './client'
import type {
  AiChatMessage,
  AiChatRequest,
  AiChatResponse,
  AiChatSession,
  AiTranscribeRequest,
  ReviewSubmission,
  TaskSubmitResponse,
} from '../models/types'

interface ChatStreamHandlers {
  onSession?: (sessionId: string) => void
  onDelta?: (content: string) => void
  onDone?: (response: AiChatResponse) => void
}

export const aiApi = {
  transcribe(req: AiTranscribeRequest): Promise<ApiResult<TaskSubmitResponse>> {
    return apiFetch('/ai/transcribe', { method: 'POST', json: req })
  },

  submitReview(req: ReviewSubmission): Promise<ApiResult<TaskSubmitResponse[]>> {
    return apiFetch('/ai/review-tasks', { method: 'POST', json: req })
  },

  cancelReview(id: string): Promise<ApiResult<boolean>> {
    return apiFetch('/ai/review-tasks/' + encodeURIComponent(id), { method: 'DELETE' })
  },

  listChatSessions(): Promise<ApiResult<AiChatSession[]>> {
    return apiFetch('/ai/chat/sessions')
  },

  createChatSession(title?: string): Promise<ApiResult<AiChatSession>> {
    return apiFetch('/ai/chat/sessions', { method: 'POST', json: { title } })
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
    const result = await toApiResult(consumeStream<Record<string, unknown>>({
      signal,
      open: connection => openChat(req, connection),
      receive: frame => handleChatEvent(frame, handlers),
    }))
    // 用户主动停止保留已收到的文字，传输错误仍交给会话控制器。
    return signal?.aborted ? apiSuccess(undefined) : result
  },
}

async function openChat(req: AiChatRequest, signal: AbortSignal): Promise<ReadableStream<Uint8Array>> {
  const response = await authenticatedFetch(getBaseURL() + '/ai/chat/stream', { method: 'POST', json: req, signal })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({} as Record<string, unknown>))
    throw apiErrorFromResponse(response.status, payload)
  }
  if (!response.body) throw new ApiError({ key: 'runtime.api.streamUnsupported' })
  return response.body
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
    throw apiErrorFromResponse(502, parsed.data)
  }
}
