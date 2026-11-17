import type { AiChatMessage, AiChatRun } from '../models/types'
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
  const replacementText = (match[2] ?? '').replace(/\r?\n$/, '')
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
