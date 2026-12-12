import { tokenizeJianpuLine } from './jianpuSyntax'

export interface Span {
  type: string
  text: string
}

// Keep the original whitespace and offsets so the native caret overlays the colored text.
export function measureEditorTokens(draft: string): Span[] {
  const spans: Span[] = []
  for (const line of draft.split(/(\n)/)) {
    for (const token of tokenizeJianpuLine(line)) {
      if (!['note', 'chord', 'tuplet', 'rest'].includes(token.type)) {
        spans.push(token)
        continue
      }
      const parts = token.text.split(/((?<![a-z])(?:[whs]|q(?![sf])|d+)|[',]+|[~+[\]()$])/)
      for (const text of parts) {
        if (!text) continue
        const type = /^[whqsd]+$/.test(text) ? 'duration'
          : /^[',]+$/.test(text) ? 'octave'
            : /^[~+[\]()$]$/.test(text) ? 'operator' : 'note'
        spans.push({ text, type })
      }
    }
  }
  return spans
}

interface Size { width: number; height: number }
interface Bounds { left: number; right: number; top: number; bottom: number }

const edge = 8
const gap = 4

function fit(value: number, limit: number): number {
  const inset = Math.max(0, Math.min(edge, limit / 2))
  return Math.max(inset, Math.min(value, limit - inset))
}

// All dimensions here are viewport-local CSS pixels, independent of score zoom.
export function measureEditorLayout(
  host: Size,
  popup: Size,
  slot: Bounds,
  ink: Pick<Bounds, 'top' | 'bottom'>,
  neighbors: readonly Bounds[],
) {
  const left = fit((slot.left + slot.right - popup.width) / 2, host.width - popup.width)
  let above = edge
  let below = host.height - edge
  for (const box of neighbors) {
    if (box.right <= left - gap || box.left >= left + popup.width + gap) continue
    if (box.top >= ink.bottom) below = Math.min(below, box.top)
    if (box.bottom <= ink.top) above = Math.max(above, box.bottom)
  }

  const spaceBelow = below - ink.bottom
  const spaceAbove = ink.top - above
  const needed = popup.height + 2 * gap
  // When both gaps are tight, never let clamping push the editor back over
  // the selected notes if there is enough space on the other side.
  const roomBelow = host.height - edge - ink.bottom
  const roomAbove = ink.top - edge
  const canFitBelow = roomBelow >= popup.height + gap
  const canFitAbove = roomAbove >= popup.height + gap
  const useBelow = canFitAbove && canFitBelow
    ? spaceBelow >= needed || (spaceAbove < needed && spaceBelow >= spaceAbove)
    : roomBelow >= roomAbove
  let topEdge = Math.max(slot.top, ink.top - 10)
  let bottomEdge = Math.min(slot.bottom, ink.bottom + 9)
  let top: number
  if (useBelow) {
    // Spend the selection's padding first when two systems are close together.
    top = Math.max(ink.bottom + gap, Math.min(bottomEdge + gap, below - popup.height - gap))
    bottomEdge = Math.min(bottomEdge, top - 2)
  } else {
    top = Math.min(ink.top - popup.height - gap, Math.max(topEdge - popup.height - gap, above + gap))
    topEdge = Math.max(topEdge, top + popup.height + 2)
  }
  return {
    left,
    top: fit(top, host.height - popup.height),
    selection: { left: slot.left, top: topEdge, width: slot.right - slot.left, height: bottomEdge - topEdge },
  }
}
