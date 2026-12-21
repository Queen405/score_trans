import { pendingMeasures, reviewItem, suggestions, type ReviewRun } from './measureReview'
import type { AiMeasureReviewResponse } from '../models/types'

const prefix = 'score-trans:pending-review:'
export const reviewQueuePrefix = 'score-trans:review-queue:'
const attentionPrefix = 'score-trans:review-attention:'

export function savePendingReview(batch: number, text: string, run: ReviewRun): void {
  const rows = pendingMeasures(run)
  if (!rows.length) localStorage.removeItem(prefix + batch)
  else localStorage.setItem(prefix + batch, JSON.stringify({ text, rows }))
}

function validRow(row: AiMeasureReviewResponse): boolean {
  return Number.isSafeInteger(row.start) && row.start >= 0
    && typeof row.original_text === 'string' && !!row.original_text.trim()
    && typeof row.result === 'string' && !!row.result.trim()
}

export function saveReviewAttention(batch: number, text: string, measures: string[]): void {
  const key = attentionPrefix + batch
  if (!measures.length) localStorage.removeItem(key)
  else localStorage.setItem(key, JSON.stringify({ text, measures: [...new Set(measures)] }))
}

export function loadReviewAttention(batch: number, text: string): string[] {
  const saved = JSON.parse(localStorage.getItem(attentionPrefix + batch) ?? 'null')
  return saved?.text === text && Array.isArray(saved.measures)
    && saved.measures.every((item: unknown) => typeof item === 'string') ? saved.measures : []
}

export function loadPendingReview(batch: number, text: string): ReviewRun | undefined {
  const raw = localStorage.getItem(prefix + batch)
  if (!raw) return
  const saved = JSON.parse(raw)
  if (saved?.text !== text || !Array.isArray(saved.rows) || !saved.rows.every(validRow)) return
  const run = { items: saved.rows.map(reviewItem) }
  return suggestions(run, text)?.length ? run : undefined
}

export function clearPendingReviews(batch?: number): void {
  if (batch !== undefined) {
    localStorage.removeItem(prefix + batch)
    localStorage.removeItem(reviewQueuePrefix + batch)
  }
  else for (const key of Object.keys(localStorage)) {
    if (key.startsWith(prefix) || key.startsWith(reviewQueuePrefix) || key.startsWith(attentionPrefix)) localStorage.removeItem(key)
  }
}
