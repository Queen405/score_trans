import type { AiChatMessage, AiChatRun, SyntaxDiagnostic } from '../models/types'
import { sequenceEdits } from './textDiff'

export interface AssistantEditProposal {
  runId: string
  messageId: number
  scope: 'page' | 'selection'
  targetBatchId: string | null
  targetPageId: string
  targetPageIndex: number
  baseText: string
  baseHash: string
  replacementText: string
  proposedText: string
}

export interface AssistantDiffLine {
  kind: 'context' | 'removed' | 'added' | 'ellipsis'
  text: string
}

const EDIT_BLOCK_PATTERN = /```(jianpu|jianpu-selection)\r?\n([\s\S]*?)```/g

export function extractAssistantEditProposal(
  message: AiChatMessage,
  run: AiChatRun,
): AssistantEditProposal | null {
  if (
    message.role !== 'assistant'
    || message.id <= 0
    || !message.run_id
    || message.run_id !== run.id
    || !run.context?.text_hash
    || !run.context.jianpu_text
  ) return null

  const matches = [...message.content.matchAll(EDIT_BLOCK_PATTERN)]
  if (matches.length !== 1) return null
  const match = matches[0]
  const scope = match[1] === 'jianpu-selection' ? 'selection' : 'page'
  const baseText = run.context.jianpu_text
  let replacementText = (match[2] ?? '').replace(/\r\n?/g, '\n').replace(/\n$/, '')
  if (/\n$/.test(baseText) && !replacementText.endsWith('\n')) replacementText += '\n'
  if (baseText.includes('\r\n')) replacementText = replacementText.replace(/\n/g, '\r\n')
  const selection = run.context.selection
  if (scope === 'selection' && (!selection || selection.end <= selection.start)) return null
  const proposedText = scope === 'selection' && selection
    ? baseText.slice(0, selection.start) + replacementText + baseText.slice(selection.end)
    : replacementText

  return {
    runId: run.id,
    messageId: message.id,
    scope,
    targetBatchId: run.context.batch_id ?? null,
    targetPageId: run.context.page_id ?? '',
    targetPageIndex: run.context.page_index ?? 0,
    baseText,
    baseHash: run.context.text_hash,
    replacementText,
    proposedText,
  }
}

export function buildAssistantLineDiff(
  base: string,
  target: string,
  contextLines = 2,
): AssistantDiffLine[] {
  const baseLines = base.split('\n')
  const targetLines = target.split('\n')
  const edits = sequenceEdits(baseLines, targetLines) ?? [{
    start: 0,
    end: baseLines.length,
    replacement: targetLines,
  }]
  const output: AssistantDiffLine[] = []
  let cursor = 0

  for (const edit of edits) {
    const contextStart = Math.max(cursor, edit.start - contextLines)
    if (contextStart > cursor) output.push({ kind: 'ellipsis', text: '…' })
    for (const line of baseLines.slice(contextStart, edit.start)) {
      output.push({ kind: 'context', text: line })
    }
    for (const line of baseLines.slice(edit.start, edit.end)) {
      output.push({ kind: 'removed', text: line })
    }
    for (const line of edit.replacement) {
      output.push({ kind: 'added', text: line })
    }
    cursor = edit.end
  }
  const trailing = baseLines.slice(cursor, cursor + contextLines)
  if (cursor < baseLines.length - trailing.length) output.push({ kind: 'ellipsis', text: '…' })
  for (const line of trailing) output.push({ kind: 'context', text: line })
  return output
}

export type AssistantHunkStatus = 'pending' | 'accepted' | 'rejected'

export interface AssistantEditHunk {
  id: string
  start: number
  end: number
  baseLines: string[]
  replacementLines: string[]
  status: AssistantHunkStatus
}

export function buildAssistantEditHunks(
  base: string,
  target: string,
): AssistantEditHunk[] {
  const baseLines = base.split('\n')
  const targetLines = target.split('\n')
  const edits = sequenceEdits(baseLines, targetLines) ?? [{
    start: 0,
    end: baseLines.length,
    replacement: targetLines,
  }]
  return edits.map((edit, index) => ({
    id: `hunk-${index + 1}-${edit.start}-${edit.end}`,
    start: edit.start,
    end: edit.end,
    baseLines: baseLines.slice(edit.start, edit.end),
    replacementLines: [...edit.replacement],
    status: 'pending',
  }))
}

/** Apply only the selected statuses; original offsets are safe in reverse order. */
export function applyAssistantHunks(
  base: string,
  hunks: AssistantEditHunk[],
  included: readonly AssistantHunkStatus[],
): string {
  const includedStatuses = new Set(included)
  const lines = base.split('\n')
  for (const hunk of [...hunks].sort((left, right) => right.start - left.start)) {
    if (!includedStatuses.has(hunk.status)) continue
    lines.splice(hunk.start, hunk.end - hunk.start, ...hunk.replacementLines)
  }
  return lines.join('\n')
}

/** Count only errors absent from the source, ignoring offsets shifted by edits. */
export function countIntroducedAssistantErrors(
  baseline: SyntaxDiagnostic[],
  proposed: SyntaxDiagnostic[],
): number {
  const remaining = new Map<string, number>()
  for (const item of baseline) {
    const key = `${item.severity}\0${item.measure ?? ''}\0${item.message}`
    remaining.set(key, (remaining.get(key) ?? 0) + 1)
  }
  let count = 0
  for (const item of proposed) {
    if (item.severity !== 'error') continue
    const key = `${item.severity}\0${item.measure ?? ''}\0${item.message}`
    const available = remaining.get(key) ?? 0
    if (available > 0) remaining.set(key, available - 1)
    else count += 1
  }
  return count
}
