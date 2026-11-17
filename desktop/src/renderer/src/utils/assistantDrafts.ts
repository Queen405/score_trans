const DRAFT_STORAGE_KEY = 'score-trans-ai-assistant-drafts-v1'
const MAX_DRAFTS = 50
const MAX_DRAFT_LENGTH = 8000

interface StoredDraft {
  text: string
  updatedAt: number
}

export function loadAssistantDraft(sessionId: string): string {
  return readDrafts()[sessionId]?.text ?? ''
}

export function saveAssistantDraft(sessionId: string, text: string): void {
  try {
    const drafts = readDrafts()
    if (text.trim()) {
      drafts[sessionId] = {
        text: text.slice(0, MAX_DRAFT_LENGTH),
        updatedAt: Date.now(),
      }
    } else {
      delete drafts[sessionId]
    }
    const entries = Object.entries(drafts)
      .sort(([, left], [, right]) => right.updatedAt - left.updatedAt)
      .slice(0, MAX_DRAFTS)
    localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(Object.fromEntries(entries)))
  } catch {
    // Storage restrictions must never block sending a message.
  }
}

function readDrafts(): Record<string, StoredDraft> {
  try {
    const parsed = JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY) || '{}') as unknown
    if (!parsed || typeof parsed !== 'object') return {}
    return Object.fromEntries(
      Object.entries(parsed).flatMap(([key, value]) => {
        if (!value || typeof value !== 'object') return []
        const candidate = value as Partial<StoredDraft>
        return typeof candidate.text === 'string' && typeof candidate.updatedAt === 'number'
          ? [[key, { text: candidate.text, updatedAt: candidate.updatedAt }]]
          : []
      }),
    )
  } catch {
    return {}
  }
}
