import { computed, ref, watch, nextTick } from 'vue'
import type { CSSProperties } from 'vue'
import { useZoomPan } from './useZoomPan'
import { sanitizeSvg } from '../utils/svgSanitizer'
import { type MeasureChange } from '../utils/measureEdits'
import type { PublicationMeasureEdit, RenderPageMeasureBox } from '../models/types'
import type { BatchMeasurePreviewResponse } from '../models/contracts'
import { useMeasureDrawing } from './useMeasureDrawing'
import type { Ref } from 'vue'
interface MeasureEditorProps {
  svgFileId: string
  measureBoxes: RenderPageMeasureBox[]
  acceptedMeasureEdits: MeasureChange[]
  measurePageTexts: Record<number, string>
  editableMeasures: boolean
  previewMeasure?: (edit: PublicationMeasureEdit, signal: AbortController['signal']) => Promise<BatchMeasurePreviewResponse | null>
}

interface MeasureEditorSession {
  box: RenderPageMeasureBox
  original: string
  pendingDraft: string | null
  selectionStart: number
  selectionEnd: number
  selectionDirection: 'forward' | 'backward' | 'none'
  restoreFocus: boolean
}

interface MeasureEditorOptions {
  mountedSvgFileId: Ref<string>
  props: MeasureEditorProps
  svgRoot: () => SVGSVGElement | null
  emit: (event: 'commit-measure', edit: PublicationMeasureEdit & { onSettled: (accepted: boolean) => void }) => void
  svgHostRef: Ref<HTMLElement | undefined>
  zp: ReturnType<typeof useZoomPan>
  containerRef: Ref<HTMLElement | undefined>
}


/** 小节热区使用谱面的坐标系，编辑框按屏幕定位。确认同一草稿时复用正在提交的请求。 */
export function useMeasureEditor({ mountedSvgFileId, props, svgRoot, emit, svgHostRef, zp, containerRef }: MeasureEditorOptions) {
  const measureTextareaRef = ref<HTMLTextAreaElement>()
  const measureEditor = ref<MeasureEditorSession | null>(null)
  const measureDraft = ref('')
  const measureEditorRows = computed(() => Math.min(6, measureDraft.value.split('\n').length))
  const measureDraftError = ref('')
  let undoDraftSvg: (() => void) | null = null
  const undoAcceptedEdits = new Map<string, () => void>()
  let pendingCommit: Promise<boolean> | null = null

  function restoreMeasureDraft(): void {
    const undo = undoDraftSvg
    undoDraftSvg = null
    undo?.()
  }

  function renderAcceptedEdit(change: MeasureChange): void {
    if (!change.previewSvg && change.text.trim()) return
    const svg = change.previewSvg ? sanitizeSvg(change.previewSvg) : null
    const undo = replaceMeasureDrawing(change.box, change.original, change.text, svg)
    if (undo) undoAcceptedEdits.set(measureKey(change.box), undo)
  }

  function renderAcceptedEdits(): void {
    restoreMeasureDraft()
    for (const undo of undoAcceptedEdits.values()) undo()
    undoAcceptedEdits.clear()
    if (mountedSvgFileId.value !== props.svgFileId) return
    for (const change of props.acceptedMeasureEdits) renderAcceptedEdit(change)
  }
  const { replaceMeasureDrawing, measureKey } = useMeasureDrawing({ svgRoot })

  function showMeasureDraft(editor: MeasureEditorSession, result: BatchMeasurePreviewResponse): void {
    restoreMeasureDraft()
    measureDraftError.value = result.error ?? ''
    if (result.error || mountedSvgFileId.value !== props.svgFileId || (!result.svg && measureDraft.value.trim())) return
    const key = measureKey(editor.box)
    const accepted = props.acceptedMeasureEdits.find((change) => measureKey(change.box) === key)
    undoAcceptedEdits.get(key)?.()
    undoAcceptedEdits.delete(key)
    const preview = result.svg ? sanitizeSvg(result.svg) : null
    const undo = replaceMeasureDrawing(editor.box, accepted?.original ?? editor.original, measureDraft.value, preview)
    undoDraftSvg = () => {
      undo?.()
      if (accepted) renderAcceptedEdit(accepted)
    }
  }

  watch([measureEditor, measureDraft, () => props.svgFileId], ([editor, draft, fileId], _previous, onCleanup) => {
    if (!editor || editor.pendingDraft !== null) return
    measureDraftError.value = ''
    if (draft === editor.original) {
      restoreMeasureDraft()
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const result = await props.previewMeasure?.({ box: editor.box, original: editor.original, draft }, controller.signal)
        if (result && !controller.signal.aborted && props.svgFileId === fileId && editor.pendingDraft === null) {
          showMeasureDraft(editor, result)
        }
      } catch {
        // The last source edit remains in the textarea while the preview retries.
      }
    }, 100)
    onCleanup(() => {
      window.clearTimeout(timer)
      controller.abort()
    })
  })

  function measureOriginalText(box: RenderPageMeasureBox): string {
    const start = box.source_start
    const end = box.source_end
    if (start === null || start === undefined || end === null || end === undefined) return ''
    const pageIndex = box.source_page_index
    if (pageIndex === null || pageIndex === undefined) return ''
    const pageText = props.measurePageTexts[pageIndex]
    if (typeof pageText !== 'string') return ''
    // Offsets are UTF-16 code units, matching JavaScript string indexes.
    return pageText.slice(start, end)
  }

  function clearMeasureHotZones(): void {
    svgRoot()?.querySelectorAll('.measure-hot-zone').forEach((node) => node.remove())
  }

  /** Highlight the measure whose editor is open; clear it when it closes. */
  function syncMeasureSelection(): void {
    const svg = svgRoot()
    if (!svg) return
    const editor = measureEditor.value
    const activeKey = editor ? measureKey(editor.box) : null
    svg.querySelectorAll('.measure-hot-zone').forEach((node) => {
      if (node.getAttribute('data-measure-key') === activeKey) {
        node.classList.add('is-selected')
      } else {
        node.classList.remove('is-selected')
      }
    })
  }

  function canEditMeasure(box: RenderPageMeasureBox): boolean {
    if (box.source_start === null || box.source_start === undefined) return false
    if (box.source_end === null || box.source_end === undefined) return false
    const pageIndex = box.source_page_index
    if (pageIndex === null || pageIndex === undefined) return false
    return typeof props.measurePageTexts[pageIndex] === 'string'
  }

  function mountMeasureHotZones(): void {
    const svg = svgRoot()
    const content = svg?.querySelector<SVGGElement>('.publication-content')
    if (!svg || !content) return
    if (!props.editableMeasures) {
      clearMeasureHotZones()
      return
    }
    const previous = new Map(
      Array.from(content.querySelectorAll<SVGGraphicsElement>('.measure-hot-zone'))
        .map((rect) => [rect.getAttribute('data-measure-key'), rect]),
    )
    const boxes = props.measureBoxes
    for (const box of boxes) {
      // A box without a resolvable source range cannot be edited safely.
      if (!canEditMeasure(box)) continue
      const key = measureKey(box)
      let rect = previous.get(key)
      if (rect) {
        previous.delete(key)
      } else {
        rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
        rect.setAttribute('class', 'measure-hot-zone')
        rect.setAttribute('data-measure-key', key)
        rect.addEventListener('click', (event) => {
          // Ctrl/Cmd-click takes priority and locates the original staff.
          if (event.ctrlKey || event.metaKey || mountedSvgFileId.value !== props.svgFileId) return
          const current = props.measureBoxes
            .find((item) => measureKey(item) === key)
          if (!current) return
          event.stopPropagation()
          selectMeasure(current)
        })
        content.appendChild(rect)
      }
      const geometry = box
      if (!geometry || geometry.width <= 0 || geometry.height <= 0) {
        rect.remove()
        continue
      }
      rect.classList.toggle('has-local-edit', props.acceptedMeasureEdits.some((change) => measureKey(change.box) === key))
      for (const [name, value] of Object.entries({
        x: geometry.x - 2, y: geometry.y - 2, width: geometry.width + 4, height: geometry.height + 4,
      })) {
        if (rect.getAttribute(name) !== String(value)) rect.setAttribute(name, String(value))
      }
    }
    for (const rect of previous.values()) rect.remove()
    syncMeasureSelection()
  }

  async function selectMeasure(box: RenderPageMeasureBox): Promise<void> {
    const editor = measureEditor.value
    if (editor && measureKey(editor.box) === measureKey(box)) {
      measureTextareaRef.value?.focus({ preventScroll: true })
      return
    }
    if (!(await flushMeasureEdit())) return
    const next = props.measureBoxes.find((item) => measureKey(item) === measureKey(box))
    if (next && canEditMeasure(next)) openMeasureEditor(next)
  }

  function openMeasureEditor(box: RenderPageMeasureBox): void {
    restoreMeasureDraft()
    const original = measureOriginalText(box)
    measureEditor.value = {
      box,
      original,
      pendingDraft: null,
      selectionStart: original.length,
      selectionEnd: original.length,
      selectionDirection: 'none',
      restoreFocus: true,
    }
    measureDraft.value = original
    void nextTick(() => {
      const element = measureTextareaRef.value
      if (!element) return
      element.focus()
      element.setSelectionRange(element.value.length, element.value.length)
    })
  }

  function captureMeasureEditorState(): void {
    const editor = measureEditor.value
    const element = measureTextareaRef.value
    if (!editor || !element) return
    editor.selectionStart = element.selectionStart
    editor.selectionEnd = element.selectionEnd
    editor.selectionDirection = element.selectionDirection
    editor.restoreFocus = document.activeElement === element
  }

  function restoreMeasureEditorState(): void {
    const editor = measureEditor.value
    if (!editor) return
    void nextTick(() => {
      const element = measureTextareaRef.value
      if (!element || measureEditor.value !== editor) return
      if (editor.restoreFocus) element.focus({ preventScroll: true })
      element.setSelectionRange(
        editor.selectionStart,
        editor.selectionEnd,
        editor.selectionDirection,
      )
    })
  }

  function cancelMeasureEdit(): void {
    if (measureEditor.value?.pendingDraft != null) return
    restoreMeasureDraft()
    measureEditor.value = null
    measureDraft.value = ''
  }

  function commitMeasureEdit(): Promise<boolean> {
    if (pendingCommit) return pendingCommit
    const editor = measureEditor.value
    const draft = measureDraft.value
    if (!editor || draft === editor.original) return Promise.resolve(true)
    if (editor.box.source_start == null || editor.box.source_end == null) return Promise.resolve(false)
    captureMeasureEditorState()
    editor.pendingDraft = draft
    const task = new Promise<boolean>((resolve) => {
      emit('commit-measure', {
        box: editor.box, original: editor.original, draft,
        onSettled: (accepted) => {
          if (measureEditor.value !== editor) {
            resolve(false)
            return
          }
          editor.pendingDraft = null
          if (accepted) {
            const box = props.measureBoxes.find((item) => measureKey(item) === measureKey(editor.box))
            if (box) editor.box = box
            editor.original = draft
          } else {
            restoreMeasureEditorState()
          }
          resolve(accepted)
        },
      })
    })
    pendingCommit = task
    void task.finally(() => {
      if (pendingCommit === task) pendingCommit = null
    })
    return task
  }

  function flushMeasureEdit(): Promise<boolean> {
    return commitMeasureEdit()
  }

  async function confirmMeasureEdit(): Promise<void> {
    const editor = measureEditor.value
    if (editor && await flushMeasureEdit() && measureEditor.value === editor) {
      cancelMeasureEdit()
    }
  }

  function handleMeasureOutsideClick(event: MouseEvent): void {
    if (!measureEditor.value || !measureTextareaRef.value) return
    const target = event.target
    // Selecting a diagnostic must never confirm an unfinished measure draft.
    if (target instanceof Element && target.closest('[data-syntax-diagnostic-target]')) return
    if (target instanceof Node && measureTextareaRef.value.closest('.measure-editor')?.contains(target)) return
    // The measure click handler performs the switch after the edit is accepted.
    if (!event.ctrlKey && !event.metaKey && target instanceof SVGGraphicsElement
      && target.closest('.measure-hot-zone') && svgHostRef.value?.contains(target)) return
    void confirmMeasureEdit()
  }

  // The editor is a fixed-size box pinned just below its measure, so it does not
  // grow with the page zoom the way an in-SVG overlay would.
  const MEASURE_EDITOR_MIN_WIDTH = 260
  const MEASURE_EDITOR_GAP = 6
  // Padding, borders, the gap and the two action buttons: everything in the popup
  // that is not the draft text itself.
  const MEASURE_EDITOR_CHROME = 130
  const MEASURE_EDITOR_HEIGHT = 40

  let measureEditorCharWidthCache = 0
  /** Advance of one character in the editor's monospace font, measured once. */
  function measureEditorCharWidth(): number {
    if (measureEditorCharWidthCache > 0) return measureEditorCharWidthCache
    const context = document.createElement('canvas').getContext('2d')
    if (!context) return 7.8
    context.font = '13px ui-monospace, SFMono-Regular, Consolas, monospace'
    measureEditorCharWidthCache = context.measureText('0'.repeat(40)).width / 40
    return measureEditorCharWidthCache
  }

  // Position the editor under the measure, following zoom and pan. The zoom
  // values are read explicitly so the computed re-evaluates when the view moves.
  const measureEditorStyle = computed<CSSProperties>(() => {
    const editor = measureEditor.value
    if (!editor) return { display: 'none' }
    // Reactive dependencies: zoom/pan must reposition the editor.
    void zp.scale.value
    void zp.tx.value
    void zp.ty.value
    const svg = svgRoot()
    const container = containerRef.value
    if (!svg || !container) return { display: 'none' }
    const key = measureKey(editor.box)
    const rect = svg.querySelector<SVGGraphicsElement>(`.measure-hot-zone[data-measure-key="${key}"]`)
    if (!rect) return { display: 'none' }
    const box = rect.getBoundingClientRect()
    const host = container.getBoundingClientRect()
    // Always one line: size the popup to the draft so it grows sideways, and
    // only fall back to scrolling once the draft exceeds what the viewport allows.
    const textWidth = Math.max(8, measureDraft.value.length) * measureEditorCharWidth()
    const desired = textWidth + MEASURE_EDITOR_CHROME
    const width = Math.min(desired, Math.max(MEASURE_EDITOR_MIN_WIDTH, host.width - 8))
    const estimatedHeight = MEASURE_EDITOR_HEIGHT
    // Centre horizontally on the measure, then keep it inside the viewport.
    let left = box.left - host.left + (box.width - width) / 2
    left = Math.max(4, Math.min(left, host.width - width - 4))
    let top = box.bottom - host.top + MEASURE_EDITOR_GAP
    // Flip above the measure when there is no room below it.
    if (top + estimatedHeight > host.height - 4) {
      const above = box.top - host.top - MEASURE_EDITOR_GAP - estimatedHeight
      if (above >= 4) top = above
      else top = Math.max(4, host.height - estimatedHeight - 4)
    }
    return {
      left: `${left}px`,
      top: `${top}px`,
      width: `${width}px`,
    }
  })

  function hasPendingMeasureEdit(): boolean {
    return !!measureEditor.value && measureDraft.value !== measureEditor.value.original
  }

  function isMeasureEditorOpen(): boolean {
    return measureEditor.value !== null
  }

  return {
    measureTextareaRef, measureEditor, measureDraft, measureEditorRows, measureDraftError,
    undoAcceptedEdits, restoreMeasureDraft, renderAcceptedEdits, measureKey,
    clearMeasureHotZones, syncMeasureSelection, mountMeasureHotZones,
    captureMeasureEditorState, cancelMeasureEdit, flushMeasureEdit, confirmMeasureEdit,
    handleMeasureOutsideClick, measureEditorStyle, hasPendingMeasureEdit,
    isMeasureEditorOpen,
  }
}
