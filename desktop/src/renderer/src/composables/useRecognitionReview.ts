import { watch, watchEffect, type Ref } from 'vue'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { useWorkspaceStore } from '../stores/workspace'
import { parseJianpuPageSections } from '../utils/jianpuPageSections'
import type { ReviewCapture } from '../utils/reviewImages'
import type { SyntaxDiagnostic } from '../models/types'

interface Source {
  text: Ref<string>
  index: Ref<number>
  final: Ref<boolean>
  prepare: () => ReviewCapture | undefined
}

function problemMeasures(text: string, index: number, diagnostics: SyntaxDiagnostic[]) {
  const sections = parseJianpuPageSections(text)
  const first = sections[index]?.markerLineIndex
  const last = sections[index + 1]?.markerLineIndex ?? Infinity
  const numbers = new Set<string>()
  if (first === undefined) return numbers
  for (const item of diagnostics) {
    if (item.line <= first + 1 || item.line > last) continue
    if (item.measure && (item.severity === 'error' || item.severity === 'warning')) {
      numbers.add(String(item.measure))
    }
  }
  return numbers
}

export function useRecognitionReview(
  source: Source,
  state: { enabled: Ref<boolean>; locked: Ref<boolean> },
  start: (keys: string[], expectedText: string) => Promise<void>,
) {
  const store = useWorkspaceStore()
  const syntax = useSyntaxDiagnosticsStore()
  const enabled = () => store.autoReviewEnabled && state.enabled.value
  watch(enabled, active => {
    if (active) return
    for (const batch of Object.values(store.batchStates)) delete batch.autoReviewPageIds
  }, { flush: 'sync' })
  const available = () => enabled() && !source.final.value && !state.locked.value
  watchEffect(() => {
    const page = store.currentPage
    if (!page) return
    const pending = store.batchStates[page.batchId]?.autoReviewPageIds
    if (!pending?.includes(page.id)) return
    const text = store.currentBatchJianpuText
    if (source.text.value !== text || syntax.validatedText !== text) return
    if (!available()) return
    const numbers = problemMeasures(text, source.index.value, syntax.diagnostics)
    const capture = source.prepare()
    if (numbers.size && !capture?.boxes.length) return
    pending.splice(pending.indexOf(page.id), 1)
    const keys = capture?.boxes.filter(box => numbers.has(box.measureNumber)).map(box => box.key)
    if (keys?.length) void start(keys, text)
  }, { flush: 'post' })
}
