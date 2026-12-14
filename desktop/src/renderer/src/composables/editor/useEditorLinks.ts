import { computed, ref, onMounted, onUnmounted } from 'vue'
import type { TextAnchor } from '../../models/types'
import { sourceNoteAnchorNearOffset, textOffsetAtLineColumn } from '../../utils/sourceAnchorSelection'
import type { useEditorViewport } from './useEditorViewport'

/** 鼠标悬停、按修饰键和单击都使用同一份原谱位置映射。卸载时释放全局按键监听。 */
export function useEditorLinks(
  props: { modelValue: string; sourceAnchors: TextAnchor[] },
  emit: (event: 'locate-source', id: string | null) => void,
  viewport: ReturnType<typeof useEditorViewport>,
  emitCursorChange: () => void,
) {
  const { textareaRef, editorMetrics } = viewport
  const ctrlPressed = ref(false)
  const pointerTextPosition = ref<{ offset: number; horizontalBias: number } | null>(null)
  const ctrlHoverAnchor = computed(() => ctrlPressed.value ? anchorAt(pointerTextPosition.value) : null)
  const ctrlHoverOffset = computed(() => ctrlHoverAnchor.value?.start_utf16 ?? null)

  function anchorAt(position: typeof pointerTextPosition.value) {
    return position && sourceNoteAnchorNearOffset(
      props.sourceAnchors, props.modelValue, position.offset, position.horizontalBias,
    )
  }

  function textPositionAtPointer(
    event: MouseEvent,
  ): { offset: number; horizontalBias: number } | null {
    const textarea = textareaRef.value
    if (!textarea) return null
    const rect = textarea.getBoundingClientRect()
    const x = event.clientX - rect.left - editorMetrics.value.paddingLeft + textarea.scrollLeft
    const y = event.clientY - rect.top - editorMetrics.value.paddingTop + textarea.scrollTop
    const lineIndex = Math.floor(y / editorMetrics.value.lineHeight)
    const columnWithFraction = x / editorMetrics.value.charWidth
    const column = Math.floor(columnWithFraction)
    const lines = props.modelValue.split('\n')
    if (lineIndex < 0 || lineIndex >= lines.length || column < 0) return null
    const offset = textOffsetAtLineColumn(props.modelValue, lineIndex, column)
    return offset === null ? null : {
      offset,
      horizontalBias: columnWithFraction - column,
    }
  }

  function handleEditorMouseMove(event: MouseEvent): void {
    pointerTextPosition.value = textPositionAtPointer(event)
    ctrlPressed.value = event.ctrlKey || event.metaKey
  }

  function clearCtrlHover(): void {
    pointerTextPosition.value = null
    ctrlPressed.value = false
  }

  function handleEditorKeyUp(event: KeyboardEvent): void {
    emitCursorChange()
    handleWindowKeyUp(event)
  }

  function handleWindowKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Control' || event.key === 'Meta') ctrlPressed.value = true
  }

  function handleWindowKeyUp(event: KeyboardEvent): void {
    if (event.key === 'Control' || event.key === 'Meta') ctrlPressed.value = false
  }

  function handleEditorClick(event: MouseEvent): void {
    emitCursorChange()
    if (event.button !== 0 || !(event.ctrlKey || event.metaKey)) return
    event.preventDefault()
    const anchor = anchorAt(textPositionAtPointer(event))
    emit('locate-source', anchor?.source_id ?? null)
  }

  onMounted(() => {
    if (typeof window !== 'undefined') {
      window.addEventListener('keydown', handleWindowKeyDown)
      window.addEventListener('keyup', handleWindowKeyUp)
    }
  })
  onUnmounted(() => {
    if (typeof window !== 'undefined') {
      window.removeEventListener('keydown', handleWindowKeyDown)
      window.removeEventListener('keyup', handleWindowKeyUp)
    }
  })

  return {
    ctrlHoverAnchor, ctrlHoverOffset, handleEditorClick, handleEditorMouseMove,
    handleEditorKeyUp, clearCtrlHover
  }
}
