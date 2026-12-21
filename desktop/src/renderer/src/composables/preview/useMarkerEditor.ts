import { nextTick, onMounted, onUnmounted, ref, watch, type Ref } from 'vue'
import type { SourceMarkerProps } from '../useSourceMarkers'
import type { SourceMeasureBox } from '../../utils/reviewImages'

export type MarkerEvents = {
  selectSource: [sourceId: string]
  selectMeasure: [key: string, additive: boolean]
  toggleDelete: [sourceId: string]
  selectGlyph: [glyphId: string, openEditor: boolean]
}

type Emit = <K extends keyof MarkerEvents>(event: K, ...args: MarkerEvents[K]) => void
type Container = Ref<HTMLElement | undefined>

type MarkerTarget = { getBoundingClientRect: () => { left: number; right: number; top: number; bottom: number } }

function markerPosition(viewport: HTMLElement, activeTarget: MarkerTarget) {
  const viewportRect = viewport.getBoundingClientRect()
  const targetRect = activeTarget.getBoundingClientRect()
  const gap = 10
  const panelWidth = Math.min(318, Math.max(220, viewport.clientWidth - 16))
  const panelHeight = Math.min(470, Math.max(180, viewport.clientHeight - 16))
  const markerCenterX = (targetRect.left + targetRect.right) / 2 - viewportRect.left
  const markerCenterY = (targetRect.top + targetRect.bottom) / 2 - viewportRect.top
  const left = markerCenterX + panelWidth + gap <= viewport.clientWidth - 8
    ? markerCenterX + gap
    : markerCenterX - panelWidth - gap >= 8
      ? markerCenterX - panelWidth - gap
      : Math.max(8, Math.min(viewport.clientWidth - panelWidth - 8, markerCenterX - panelWidth / 2))
  const top = Math.max(8, Math.min(viewport.clientHeight - panelHeight - 8, markerCenterY - 40))
  return { left: `${left}px`, top: `${top}px` }
}

function useMarkerObservers(containerRef: Container, updateEditorPosition: () => void) {
  let markerPositionObserver: InstanceType<typeof window.MutationObserver> | null = null
  let markerResizeObserver: ResizeObserver | null = null

  onMounted(() => {
    const inner = containerRef.value?.querySelector<HTMLElement>('.zp-inner')
    if (inner) {
      markerPositionObserver = new window.MutationObserver(() => updateEditorPosition())
      markerPositionObserver.observe(inner, { attributes: true, attributeFilter: ['style'] })
    }
    if (containerRef.value) {
      markerResizeObserver = new ResizeObserver(() => updateEditorPosition())
      markerResizeObserver.observe(containerRef.value)
    }
  })
  onUnmounted(() => {
    markerPositionObserver?.disconnect()
    markerResizeObserver?.disconnect()
  })
}

function useMarkerPosition(props: SourceMarkerProps, containerRef: Container, editorVisible: Ref<boolean>) {
  const editorPosition = ref<Record<string, string>>({ left: '8px', top: '8px' })
  function updateEditorPosition(target: MarkerTarget | null = null): void {
    if (!props.editable || !editorVisible.value) return
    const viewport = containerRef.value
    const inner = viewport?.querySelector<HTMLElement>('.zp-inner')
    const activeTarget = target ?? (props.selectedSourceId
      ? inner?.querySelector(`[data-source-id="${window.CSS.escape(props.selectedSourceId)}"]`)
      : props.selectedGlyphId
        ? inner?.querySelector(`[data-glyph-id="${window.CSS.escape(props.selectedGlyphId)}"]`)
        : null)
    if (!viewport || !activeTarget) return

    editorPosition.value = markerPosition(viewport, activeTarget)
  }

  watch(() => props.editable, (editable) => {
    if (!editable) editorVisible.value = false
  })

  watch(() => [props.selectedSourceId, props.selectedGlyphId] as const, async () => {
    await nextTick()
    updateEditorPosition()
  })

  useMarkerObservers(containerRef, updateEditorPosition)
  return { editorPosition, updateEditorPosition }
}

export function useMarkerEditor(
  props: SourceMarkerProps, containerRef: Container,
  sourceMeasureBoxes: Readonly<Ref<SourceMeasureBox[]>>, emit: Emit,
) {
  const editorVisible = ref(false)
  const { editorPosition, updateEditorPosition } = useMarkerPosition(props, containerRef, editorVisible)

  function selectMeasure(key: string, event: Event): void {
    if (props.busy) return
    const pointer = event as MouseEvent
    emit('selectMeasure', key, pointer.ctrlKey || pointer.metaKey)
  }

  const editor = { props, editorVisible, updateEditorPosition, emit }
  return {
    editorVisible, editorPosition, selectMeasure,
    ...useSourceClicks(editor, sourceMeasureBoxes, selectMeasure),
    ...useGlyphClicks(editor),
  }
}

interface Editor {
  props: SourceMarkerProps
  editorVisible: Ref<boolean>
  updateEditorPosition: (target?: MarkerTarget) => void
  emit: Emit
}

function useSourceClicks(
  editor: Editor, sourceMeasureBoxes: Readonly<Ref<SourceMeasureBox[]>>,
  selectMeasure: (key: string, event: Event) => void,
) {
  const { props, editorVisible, emit } = editor
  const { showEditor, closeMarkerEditor } = useEditorVisibility(editor)
  function selectSource(sourceId: string, event: Event): void {
    if (props.busy) return
    if (props.editable) showEditor(event)
    emit('selectSource', sourceId)
  }

  function handleSourceClick(sourceId: string, event: Event): void {
    if (props.busy) return
    if (props.editable) {
      editorVisible.value = false
      const entity = props.entities?.find((item) => item.source_id === sourceId)
      if (entity?.tag === 'inspection') return
      if (entity) {
        // 左键只切换删除状态，避免蓝色选框盖住红色的待删除轮廓。
        emit('toggleDelete', sourceId)
      }
      return
    }
    const box = sourceMeasureBoxes.value.find(item => item.sourceIds.includes(sourceId))
    if (box) selectMeasure(box.key, event)
    selectSource(sourceId, event)
  }

  return { selectSource, handleSourceClick, closeMarkerEditor }
}

function useEditorVisibility({ editorVisible, updateEditorPosition }: Editor) {
  function showEditor(event: Event): void {
    editorVisible.value = true
    updateEditorPosition(event.currentTarget as unknown as MarkerTarget)
    requestAnimationFrame(() => updateEditorPosition())
  }

  function closeMarkerEditor(): void {
    editorVisible.value = false
  }
  return { showEditor, closeMarkerEditor }
}

function useGlyphClicks({ props, editorVisible, updateEditorPosition, emit }: Editor) {
  function selectGlyph(glyphId: string, event: Event, openEditor: boolean): void {
    if (props.busy) return
    editorVisible.value = openEditor
    if (openEditor) {
      updateEditorPosition(event.currentTarget as unknown as MarkerTarget)
      requestAnimationFrame(() => updateEditorPosition())
    }
    emit('selectGlyph', glyphId, openEditor)
  }

  function handleGlyphClick(glyphId: string, event: MouseEvent): void {
    if (props.busy) return
    if (props.editable) {
      editorVisible.value = false
      emit('toggleDelete', glyphId)
      return
    }
    // 普通预览模式下，已插入的 glyph 仍可定位到简谱对应位置。
    selectGlyph(glyphId, event, false)
  }

  return { selectGlyph, handleGlyphClick }
}

export function useMeasureHover(
  props: SourceMarkerProps, containerRef: Container,
  sourceSheet: Readonly<Ref<unknown>>, showOverlay: Ref<boolean>,
) {
  // Keep the ink shield above slurs for clicks, but show the underlying measure on hover.
  const passiveMeasure = ref<string | null>(null)
  function hoverThroughMark(event: PointerEvent): void {
    if (props.editable || event.pointerType === 'touch') return
    const rect = document.elementsFromPoint(event.clientX, event.clientY)
      .find(el => el.hasAttribute('data-measure-key') && containerRef.value?.contains(el))
    passiveMeasure.value = rect?.getAttribute('data-measure-key') ?? null
  }
  watch([sourceSheet, showOverlay, () => props.editable], () => { passiveMeasure.value = null })

  return { passiveMeasure, hoverThroughMark }
}
