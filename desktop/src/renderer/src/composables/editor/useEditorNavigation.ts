import { ref, computed, nextTick, watch, onUnmounted } from 'vue'
import type { JianpuPageSummary } from '../../utils/jianpuMeasureIndex'
import { textOffsetAtLineColumn } from '../../utils/sourceAnchorSelection'
import type { useEditorViewport } from './useEditorViewport'

function useLineFlash(duration: number) {
  const key = ref(0)
  const active = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let generation = 0

  function cancel() {
    generation++
    clearTimeout(timer)
    active.value = false
  }

  function show(reveal: () => void) {
    cancel()
    const current = generation
    void nextTick(() => {
      if (generation !== current) return
      reveal()
      key.value++
      active.value = true
      timer = setTimeout(cancel, duration)
    })
  }

  onUnmounted(cancel)
  return { key, active, show, cancel }
}

/** 视口变高时浏览器会把旧滚动位置压回新上限。此时用户仍停留在指定页。 */
function usePageJumpLine(viewport: ReturnType<typeof useEditorViewport>, getText: () => string) {
  const line = ref<number | null>(null)
  watch(getText, () => { line.value = null }, { flush: 'sync' })
  watch(viewport.scrollTop, (top, previous) => {
    const el = viewport.textareaRef.value
    if (el && line.value !== null) {
      const limit = Math.max(0, el.scrollHeight - el.clientHeight)
      if (previous > limit && Math.abs(top - limit) < 1) return
    }
    line.value = null
  }, { flush: 'sync' })
  return line
}

/** 短页会共用底部滚动位置。明确跳页后保留目标，用户滚动或修改正文时重新计算。 */
function useEditorPages(
  viewport: ReturnType<typeof useEditorViewport>,
  getText: () => string,
  getPages: () => JianpuPageSummary[],
  emit: (event: 'cursor-change', offset: number) => void,
  flash: (line: number, reveal: (el: HTMLTextAreaElement) => void) => void,
) {
  const { textareaRef, scrollTop, editorMetrics } = viewport
  const jumpLine = usePageJumpLine(viewport, getText)

  const currentPageIndex = computed(() => {
    const pages = getPages()
    const el = textareaRef.value
    const top = scrollTop.value
    if (jumpLine.value === null && el && top > 0 && top + el.clientHeight >= el.scrollHeight - 1) {
      return pages.length - 1
    }
    const line = jumpLine.value ?? Math.floor((top + 1) / editorMetrics.value.lineHeight)
    return Math.max(0, pages.findLastIndex(page => page.markerLineIndex <= line))
  })

  function scrollToPage(line: number): void {
    const el = textareaRef.value
    if (!el) return
    const offset = textOffsetAtLineColumn(el.value, line, 0)
    if (offset === null) return
    el.focus({ preventScroll: true })
    el.setSelectionRange(offset, offset)
    emit('cursor-change', offset)
    flash(line, target => {
      viewport.scrollLineIntoView(target, line, 'start')
      jumpLine.value = line
    })
  }

  return { currentPageIndex, scrollToPage }
}

/** 闪烁、选区和外部跳转共用视口。新定位到达时使上一次尚未执行的跳转失效。 */
export function useEditorNavigation(
  props: { modelValue: string; errorLine: number; flashLine: number },
  emit: (event: 'cursor-change', offset: number) => void,
  viewport: ReturnType<typeof useEditorViewport>,
  getPages: () => JianpuPageSummary[],
) {
  const { textareaRef, scrollTop, editorMetrics, scrollLineIntoView, scrollRangeIntoView } = viewport
  function selectRange(
    start: number,
    end: number,
    options: { flash?: boolean; selectText?: boolean } = {},
  ): boolean {
    const element = textareaRef.value
    if (!element || start < 0 || end <= start || end > props.modelValue.length) return false
    const savedScrollTop = element.scrollTop
    element.focus()
    element.setSelectionRange(start, options.selectText === false ? start : end)
    emit('cursor-change', start)
    element.scrollTop = savedScrollTop
    const line = props.modelValue.slice(0, start).split('\n').length - 1
    if (options.flash !== false) triggerPageFlash(line)
    nextTick(() => scrollRangeIntoView(element, start, end))
    return true
  }

  function getSelectionRange(): { start: number; end: number } | null {
    const element = textareaRef.value
    if (!element) return null
    return { start: element.selectionStart ?? 0, end: element.selectionEnd ?? 0 }
  }

  function focus(): void {
    textareaRef.value?.focus()
  }

  const pageFlash = useLineFlash(1200)
  const errorBlink = useLineFlash(1400)
  const pageFlashLine = ref(-1)

  function lineStyle(line: number) {
    if (line < 0) return null
    const { paddingTop, lineHeight } = editorMetrics.value
    return {
      transform: `translateY(${paddingTop + line * lineHeight - scrollTop.value}px)`,
      height: `${lineHeight}px`,
    }
  }
  const pageFlashStyle = computed(() => lineStyle(pageFlashLine.value))
  const errorHighlightStyle = computed(() => lineStyle(props.errorLine))

  function triggerPageFlash(line: number, reveal?: (el: HTMLTextAreaElement) => void): void {
    if (line < 0 || !textareaRef.value) return
    pageFlash.show(() => {
      const el = textareaRef.value
      if (!el) return
      if (reveal) reveal(el)
      else scrollLineIntoView(el, line)
      pageFlashLine.value = line
    })
  }

  watch(() => props.errorLine, line => {
    if (line < 0) return errorBlink.cancel()
    errorBlink.show(() => {
      if (textareaRef.value) scrollLineIntoView(textareaRef.value, line)
    })
  })

  watch(() => props.flashLine, line => {
    if (line < 0) pageFlash.cancel()
    else triggerPageFlash(line)
  })

  return {
    ...useEditorPages(viewport, () => props.modelValue, getPages, emit, triggerPageFlash),
    selectRange, getSelectionRange, focus, pageFlashStyle, errorHighlightStyle,
    errorBlinkActive: errorBlink.active, errorBlinkKey: errorBlink.key,
    pageFlashActive: pageFlash.active, pageFlashKey: pageFlash.key,
  }
}
