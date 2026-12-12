import { ref, nextTick } from 'vue'
import type { CSSProperties } from 'vue'
import { useZoomPan } from './useZoomPan'
import { serializeOcrText, type OcrTextBlock } from '../utils/ocrText'
import type { Ref } from 'vue'
interface TextEmit {
  (event: 'update:ocrText', value: string): void
  (event: 'update:textAttachment', value: TextAttachmentUpdate): void
}
interface PublicationTextOptions {
  props: Readonly<{ editableOcr: boolean }>
  imgW: Ref<number>
  imgH: Ref<number>
  containerRef: Ref<HTMLElement | undefined>
  zp: ReturnType<typeof useZoomPan>
  emit: TextEmit
}


export interface TextAttachmentUpdate {
  sourcePageIndex: number
  sourceAttachmentId: string
  text?: string
  fontSize?: number
  offsetX?: number
  offsetY?: number
  deleted?: boolean
}
/** 将屏幕拖动量换回原图坐标。手工文字和来源附件分别提交。 */
export function usePublicationText({ props, imgW, imgH, containerRef, zp, emit }: PublicationTextOptions) {
  const selectedId = ref('')
  const editingId = ref('')
  const editingText = ref('')
  const ocrBlocks = ref<OcrTextBlock[]>([])
  let dragging: {
    id: string
    startClientX: number
    startClientY: number
    startBbox: number[]
    startOffsetX: number
    startOffsetY: number
  } | null = null
  let resizing: {
    id: string
    startClientX: number
    startClientY: number
    startBbox: number[]
  } | null = null
  function selectBlock(id: string): void {
    selectedId.value = id
  }

  function ocrBlockStyle(block: OcrTextBlock): CSSProperties {
    const bbox = block.bbox ?? [12, 12, 120, 36]
    const [x1, y1, x2, y2] = scaleBBoxToImage(bbox)
    const fontSize = block.fontSize ?? Math.max(10, (y2 - y1) * 0.78)
    return {
      transform: `translate3d(${x1}px, ${y1}px, 0)`,
      width: `${Math.max(24, x2 - x1)}px`,
      height: `${Math.max(18, y2 - y1)}px`,
      fontSize: `${fontSize}px`,
      cursor: props.editableOcr ? 'move' : 'default',
      pointerEvents: props.editableOcr ? 'auto' : 'none',
    }
  }

  function scaleBBoxToImage(bbox: number[]): number[] {
    if (Math.max(...bbox.map((value) => Math.abs(value))) <= 1.5) {
      return [bbox[0] * imgW.value, bbox[1] * imgH.value, bbox[2] * imgW.value, bbox[3] * imgH.value]
    }
    return bbox
  }

  function normalizeBBoxFromImage(bbox: number[]): number[] {
    return bbox.map((value) => Number(value.toFixed(3)))
  }

  function eventToImagePoint(event: MouseEvent): { x: number; y: number } | null {
    const el = containerRef.value
    if (!el) return null
    const rect = el.getBoundingClientRect()
    return {
      x: (event.clientX - rect.left - zp.tx.value) / zp.scale.value,
      y: (event.clientY - rect.top - zp.ty.value) / zp.scale.value,
    }
  }

  function addBlockAtCursor(event: MouseEvent): void {
    if (!props.editableOcr || editingId.value) return
    const point = eventToImagePoint(event)
    if (!point) return
    const width = 120
    const height = 28
    const id = `ocr-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`
    const block: OcrTextBlock = {
      id,
      text: '',
      bbox: normalizeBBoxFromImage([point.x, point.y, point.x + width, point.y + height]),
      role: 'other',
      fontSize: Number((height * 0.78).toFixed(1)),
    }
    ocrBlocks.value = [...ocrBlocks.value, block]
    selectedId.value = id
    editingId.value = id
    editingText.value = ''
    nextTick(() => {
      containerRef.value?.querySelector<HTMLInputElement>('.ocr-edit-input')?.focus()
    })
  }

  function startDrag(block: OcrTextBlock, event: MouseEvent): void {
    if (!props.editableOcr || editingId.value) return
    const bbox = scaleBBoxToImage(block.bbox ?? [12, 12, 120, 36])
    dragging = {
      id: block.id,
      startClientX: event.clientX,
      startClientY: event.clientY,
      startBbox: bbox,
      startOffsetX: block.anchor?.offset_x ?? 0,
      startOffsetY: block.anchor?.offset_y ?? 0,
    }
    selectedId.value = block.id
    document.body.style.userSelect = 'none'
  }

  function startResize(block: OcrTextBlock, event: MouseEvent): void {
    if (!props.editableOcr || editingId.value) return
    const bbox = scaleBBoxToImage(block.bbox ?? [12, 12, 120, 36])
    resizing = {
      id: block.id,
      startClientX: event.clientX,
      startClientY: event.clientY,
      startBbox: bbox,
    }
    selectedId.value = block.id
    document.body.style.userSelect = 'none'
  }

  function onDragMove(event: MouseEvent): void {
    if (resizing) {
      const dx = (event.clientX - resizing.startClientX) / zp.scale.value
      const dy = (event.clientY - resizing.startClientY) / zp.scale.value
      const minW = 24
      const minH = 18
      updateBlock(resizing.id, {
        bbox: normalizeBBoxFromImage([
          resizing.startBbox[0],
          resizing.startBbox[1],
          Math.max(resizing.startBbox[0] + minW, resizing.startBbox[2] + dx),
          Math.max(resizing.startBbox[1] + minH, resizing.startBbox[3] + dy),
        ]),
        fontSize: Number((Math.max(minH, resizing.startBbox[3] + dy - resizing.startBbox[1]) * 0.78).toFixed(1)),
      }, false)
      return
    }
    if (!dragging) return
    const dx = (event.clientX - dragging.startClientX) / zp.scale.value
    const dy = (event.clientY - dragging.startClientY) / zp.scale.value
    updateBlock(dragging.id, {
      bbox: normalizeBBoxFromImage([
        dragging.startBbox[0] + dx,
        dragging.startBbox[1] + dy,
        dragging.startBbox[2] + dx,
        dragging.startBbox[3] + dy,
      ]),
    }, false)
  }

  function endDrag(): void {
    if (!dragging && !resizing) return
    const activeDrag = dragging
    const activeResize = resizing
    if (activeDrag) {
      const block = ocrBlocks.value.find((item) => item.id === activeDrag.id)
      if (block?.bbox) {
        emitTextAttachmentUpdate(block, {
          offsetX: activeDrag.startOffsetX + block.bbox[0] - activeDrag.startBbox[0],
          offsetY: activeDrag.startOffsetY + block.bbox[1] - activeDrag.startBbox[1],
        })
      }
    } else if (activeResize) {
      const block = ocrBlocks.value.find((item) => item.id === activeResize.id)
      if (block?.fontSize !== undefined) {
        emitTextAttachmentUpdate(block, { fontSize: block.fontSize })
      }
    }
    dragging = null
    resizing = null
    document.body.style.userSelect = ''
    emitOcr()
  }

  function startEditing(block: OcrTextBlock): void {
    if (!props.editableOcr) return
    selectedId.value = block.id
    editingId.value = block.id
    editingText.value = block.text
    nextTick(() => {
      containerRef.value?.querySelector<HTMLInputElement>('.ocr-edit-input')?.focus()
    })
  }

  function commitEditing(): void {
    if (!editingId.value) return
    const text = editingText.value.trim()
    if (!text) {
      removeBlock(editingId.value)
    } else {
      updateBlock(editingId.value, { text }, true)
      const block = ocrBlocks.value.find((item) => item.id === editingId.value)
      if (block) emitTextAttachmentUpdate(block, { text })
    }
    editingId.value = ''
    editingText.value = ''
  }

  function cancelEditing(): void {
    editingId.value = ''
    editingText.value = ''
  }

  function updateBlock(id: string, patch: Partial<OcrTextBlock>, emitNow: boolean): void {
    ocrBlocks.value = ocrBlocks.value.map((block) => (block.id === id ? { ...block, ...patch } : block))
    if (emitNow) emitOcr()
  }

  function removeBlock(id: string): void {
    const removed = ocrBlocks.value.find((block) => block.id === id)
    ocrBlocks.value = ocrBlocks.value.filter((block) => block.id !== id)
    if (selectedId.value === id) selectedId.value = ''
    if (removed) emitTextAttachmentUpdate(removed, { deleted: true })
    emitOcr()
  }

  function emitTextAttachmentUpdate(
    block: OcrTextBlock,
    patch: Omit<TextAttachmentUpdate, 'sourcePageIndex' | 'sourceAttachmentId'>,
  ): void {
    if (block.sourcePageIndex === undefined || !block.sourceAttachmentId) return
    emit('update:textAttachment', {
      sourcePageIndex: block.sourcePageIndex,
      sourceAttachmentId: block.sourceAttachmentId,
      ...patch,
    })
  }

  function emitOcr(): void {
    emit('update:ocrText', serializeOcrText(ocrBlocks.value))
  }

  return {
    selectedId, editingId, editingText, ocrBlocks, selectBlock, ocrBlockStyle,
    eventToImagePoint, addBlockAtCursor, startDrag, startResize, onDragMove, endDrag,
    startEditing, commitEditing, cancelEditing, removeBlock,
  }
}
