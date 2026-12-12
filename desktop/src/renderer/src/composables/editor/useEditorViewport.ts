import { computed, ref, nextTick, onMounted, onUnmounted } from 'vue'
import { loadEditorScroll, saveEditorScroll } from '../useViewPersistence'
import { horizontalScrollIntoView } from '../../utils/editorViewport'

/** 输入框、行号栏和高亮层共用滚动坐标。测量与持久化由同一个视口实例管理。 */
export function useEditorViewport(props: { modelValue: string; scrollPersistenceKey: string | null }) {
  const gutterRef = ref<HTMLDivElement | null>(null)
  const textareaRef = ref<HTMLTextAreaElement | null>(null)
  const scrollTop = ref(0)
  const scrollLeft = ref(0)
  const editorMetrics = ref({
    charWidth: 7.8,
    lineHeight: 22.75,
    paddingLeft: 10,
    paddingTop: 8,
  })
  let resizeObserver: ResizeObserver | null = null
  const highlightScrollStyle = computed(() => ({
    transform: `translate(${-scrollLeft.value}px, ${-scrollTop.value}px)`,
  }))
  function scrollLineIntoView(el: HTMLTextAreaElement, line: number): void {
    const metrics = editorMetrics.value
    const top = metrics.paddingTop + line * metrics.lineHeight
    const bottom = top + metrics.lineHeight
    if (top < el.scrollTop) {
      el.scrollTop = Math.max(0, top - metrics.lineHeight)
    } else if (bottom > el.scrollTop + el.clientHeight) {
      el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
    }
    syncScrollPosition(el)
  }

  function scrollRangeIntoView(el: HTMLTextAreaElement, start: number, end: number): void {
    const metrics = editorMetrics.value
    const lineStart = props.modelValue.lastIndexOf('\n', Math.max(0, start - 1)) + 1
    const lineEnd = props.modelValue.indexOf('\n', start)
    const selectedEnd = lineEnd < 0 ? end : Math.min(end, lineEnd)
    const startColumn = start - lineStart
    const endColumn = Math.max(startColumn + 1, selectedEnd - lineStart)
    const line = props.modelValue.slice(0, start).split('\n').length - 1
    scrollLineIntoView(el, line)
    el.scrollLeft = horizontalScrollIntoView({
      scrollLeft: el.scrollLeft,
      clientWidth: el.clientWidth,
      paddingLeft: metrics.paddingLeft,
      charWidth: metrics.charWidth,
      startColumn,
      endColumn,
    })
    syncScrollPosition(el)
  }
  function syncScroll(e: Event): void {
    const target = e.target as HTMLTextAreaElement
    syncScrollPosition(target)
  }

  onMounted(() => {
    refreshEditorMetrics()
    const el = textareaRef.value
    if (!el) return
    const saved = loadEditorScroll(props.scrollPersistenceKey)
    if (saved) {
      scrollTop.value = saved.scrollTop
      scrollLeft.value = saved.scrollLeft
      if (gutterRef.value) gutterRef.value.scrollTop = saved.scrollTop
      nextTick(() => {
        const current = textareaRef.value
        if (!current) return
        current.scrollTop = saved.scrollTop
        current.scrollLeft = saved.scrollLeft
      })
    }
    resizeObserver = new ResizeObserver(refreshEditorMetrics)
    resizeObserver.observe(el)
  })

  onUnmounted(() => {
    if (props.scrollPersistenceKey) {
      saveEditorScroll(props.scrollPersistenceKey, {
        scrollTop: scrollTop.value,
        scrollLeft: scrollLeft.value,
      })
    }
    resizeObserver?.disconnect()
    resizeObserver = null
  })

  function syncScrollPosition(target: HTMLTextAreaElement): void {
    scrollTop.value = target.scrollTop
    scrollLeft.value = target.scrollLeft
    if (gutterRef.value) {
      gutterRef.value.scrollTop = target.scrollTop
    }
  }

  function refreshEditorMetrics(): void {
    const el = textareaRef.value
    if (!el) return

    const style = window.getComputedStyle(el)
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')
    if (context) {
      context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
    }
    const fontSize = parseFloat(style.fontSize) || 13
    editorMetrics.value = {
      charWidth: context?.measureText('0').width || fontSize * 0.6,
      lineHeight: parseFloat(style.lineHeight) || fontSize * 1.75,
      paddingLeft: parseFloat(style.paddingLeft) || 0,
      paddingTop: parseFloat(style.paddingTop) || 0,
    }
  }

  function scrollNoteIntoView(span: { line: number; startColumn: number; endColumn: number }): void {
    const el = textareaRef.value
    if (!el) return

    const metrics = editorMetrics.value
    const top = metrics.paddingTop + span.line * metrics.lineHeight
    const bottom = top + metrics.lineHeight
    const left = metrics.paddingLeft + span.startColumn * metrics.charWidth
    const right = metrics.paddingLeft + span.endColumn * metrics.charWidth

    if (top < el.scrollTop) {
      el.scrollTop = Math.max(0, top - metrics.lineHeight)
    } else if (bottom > el.scrollTop + el.clientHeight) {
      el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
    }

    if (left < el.scrollLeft) {
      el.scrollLeft = Math.max(0, left - metrics.charWidth * 2)
    } else if (right > el.scrollLeft + el.clientWidth) {
      el.scrollLeft = right - el.clientWidth + metrics.charWidth * 2
    }

    syncScrollPosition(el)
  }

  return {
    textareaRef, gutterRef, editorMetrics, scrollTop, scrollLeft,
    scrollLineIntoView, scrollRangeIntoView, scrollNoteIntoView, highlightScrollStyle, syncScroll
  }
}
