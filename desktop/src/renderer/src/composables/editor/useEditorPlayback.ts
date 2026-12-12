import { computed, ref, watch, nextTick } from 'vue'
import { findJianpuNoteSpans } from '../../utils/jianpuPlayback'
import { playbackTextHash, sourceRangeSpans, type PlaybackHighlight } from '../../utils/midiSourceMap'
import type { useEditorViewport } from './useEditorViewport'

/** 播放高亮只应用于哈希匹配的正文。松开音符仅更新高亮，新的播放焦点才触发滚动。 */
export function useEditorPlayback(
  props: { modelValue: string; playbackHighlight: PlaybackHighlight | null; currentNoteIndex: number },
  viewport: ReturnType<typeof useEditorViewport>,
) {
  const { editorMetrics, scrollTop, scrollLeft, scrollNoteIntoView } = viewport
  const noteSpans = computed(() => findJianpuNoteSpans(props.modelValue))
  const playbackSourceHash = ref('')
  watch(() => props.modelValue, async (text, _previous, onCleanup) => {
    let cancelled = false
    onCleanup(() => { cancelled = true })
    playbackSourceHash.value = ''
    const hash = await playbackTextHash(text)
    if (!cancelled) playbackSourceHash.value = hash
  }, { immediate: true })
  const activeNoteSpans = computed(() => {
    if (props.playbackHighlight !== null) {
      return props.playbackHighlight.textHash === playbackSourceHash.value
        ? sourceRangeSpans(props.modelValue, props.playbackHighlight.ranges)
        : []
    }
    return props.currentNoteIndex >= 0
      ? noteSpans.value.filter((span) => span.index === props.currentNoteIndex)
      : []
  })
  const playbackHighlightStyles = computed(() => {
    const metrics = editorMetrics.value
    return activeNoteSpans.value.map((span) => {
      const top = metrics.paddingTop + span.line * metrics.lineHeight - scrollTop.value
      const left = metrics.paddingLeft + span.startColumn * metrics.charWidth - scrollLeft.value
      const width = Math.max(metrics.charWidth, (span.endColumn - span.startColumn) * metrics.charWidth)
      return {
        transform: `translate(${left}px, ${top}px)`,
        width: `${width}px`,
        height: `${metrics.lineHeight}px`,
      }
    })
  })

  watch(activeNoteSpans, (spans) => {
    if (props.playbackHighlight !== null) return
    const span = spans[0]
    if (!span) return
    nextTick(() => scrollNoteIntoView(span))
  })

  // Note-off changes the highlight set, but only a new focus requests scrolling.
  watch([() => props.playbackHighlight?.focusRange, playbackSourceHash], ([range]) => {
    const highlight = props.playbackHighlight
    if (!range || highlight?.textHash !== playbackSourceHash.value) return
    const span = sourceRangeSpans(props.modelValue, [range])[0]
    if (span) nextTick(() => scrollNoteIntoView(span))
  })

  return {
    playbackHighlightStyles
  }
}
