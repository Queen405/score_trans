import { ref, computed, nextTick, watch, onUnmounted } from 'vue'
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

/** 闪烁、选区和外部跳转共用视口。新定位到达时使上一次尚未执行的跳转失效。 */
export function useEditorNavigation(
  props: { modelValue: string; errorLine: number; flashLine: number },
  emit: (event: 'cursor-change', offset: number) => void,
  viewport: ReturnType<typeof useEditorViewport>,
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

  function triggerPageFlash(line: number) {
    if (line < 0 || !textareaRef.value) return
    pageFlash.show(() => {
      if (textareaRef.value) scrollLineIntoView(textareaRef.value, line)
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

  function scrollToPage(markerLineIndex: number): void {
    triggerPageFlash(markerLineIndex)
    textareaRef.value?.focus()
  }

  return {
    selectRange, getSelectionRange, focus, scrollToPage, pageFlashStyle, errorHighlightStyle,
    errorBlinkActive: errorBlink.active, errorBlinkKey: errorBlink.key,
    pageFlashActive: pageFlash.active, pageFlashKey: pageFlash.key,
  }
}
