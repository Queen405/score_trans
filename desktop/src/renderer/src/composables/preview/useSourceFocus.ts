import { onUnmounted, ref, watch, nextTick } from 'vue'
import { t } from '../../i18n'
import { useMessage } from 'naive-ui'
import type { useZoomPan } from '../useZoomPan'
import type { SourceMarkerProps } from '../useSourceMarkers'
import type { Ref } from 'vue'

interface SourceFocusOptions {
  props: SourceMarkerProps
  containerRef: Ref<HTMLElement | undefined>
  imgW: Ref<number>
  zp: ReturnType<typeof useZoomPan>
}

/** 定位前等待目标页和缩放就绪。换页或重新定位时取消上一次闪烁。 */
export function useSourceFocus({ props, containerRef, imgW, zp }: SourceFocusOptions) {
  const message = useMessage()

  const focusedSourceId = ref('')
  let focusPulseTimer: number | undefined
  let focusPulseAnimation: InstanceType<typeof window.Animation> | null = null
  let focusedHalo: InstanceType<typeof window.SVGRectElement> | null = null
  let locateGeneration = 0
  const SOURCE_FOCUS_ZOOM = 1.8
  const SOURCE_FOCUS_DURATION_MS = 1500

  async function locateSource(sourceId: string): Promise<boolean> {
    if (!sourceId || !props.fileId || !props.sourceMapFileId) return false
    const generation = ++locateGeneration
    clearPulse()
    focusedSourceId.value = sourceId
    const viewport = containerRef.value
    let target: SVGGraphicsElement | null = null
    const deadline = Date.now() + 5000
    while ((!target || imgW.value <= 0) && generation === locateGeneration && Date.now() < deadline) {
      await nextTick()
      target = viewport?.querySelector<SVGGraphicsElement>(
        `[data-source-id="${window.CSS.escape(sourceId)}"]`,
      ) ?? null
      if (!target || imgW.value <= 0) {
        await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()))
      }
    }
    if (!viewport || !target || imgW.value <= 0 || generation !== locateGeneration) {
      if (generation === locateGeneration) focusedSourceId.value = ''
      return false
    }

    // 跨页定位时等待 onImgLoad 中的自适应缩放完成，避免它覆盖局部放大。
    await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()))
    if (generation !== locateGeneration) return false
    const viewportRect = viewport.getBoundingClientRect()
    const targetRect = target.getBoundingClientRect()
    const targetCenterX = targetRect.left + targetRect.width / 2 - viewportRect.left
    const targetCenterY = targetRect.top + targetRect.height / 2 - viewportRect.top
    const focusScale = Math.max(zp.scale.value, zp.fitScale.value * SOURCE_FOCUS_ZOOM)
    const scaleRatio = focusScale / zp.scale.value
    // 按音符的内容坐标同时计算缩放和平移，保证放大后目标仍精确居中。
    zp.tx.value = viewport.clientWidth / 2 - scaleRatio * (targetCenterX - zp.tx.value)
    zp.ty.value = viewport.clientHeight / 2 - scaleRatio * (targetCenterY - zp.ty.value)
    zp.scale.value = focusScale
    zp.setAutoFit(false)
    zp.applyTransform()

    // 与简谱渲染定位共用相同的琥珀色、紧凑边框和两次闪烁节奏。
    const bounds = target.getBBox()
    const pad = 1
    const halo = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    halo.setAttribute('class', 'source-flash-overlay')
    halo.setAttribute('x', String(bounds.x - pad))
    halo.setAttribute('y', String(bounds.y - pad))
    halo.setAttribute('width', String(bounds.width + pad * 2))
    halo.setAttribute('height', String(bounds.height + pad * 2))
    target.ownerSVGElement?.prepend(halo)
    focusedHalo = halo
    focusPulseAnimation = halo.animate(
      [
        { opacity: 0 },
        { opacity: 1, offset: 0.1 },
        { opacity: 0, offset: 0.4 },
        { opacity: 1, offset: 0.55 },
        { opacity: 0, offset: 0.85 },
        { opacity: 0 },
      ],
      { duration: SOURCE_FOCUS_DURATION_MS, easing: 'ease-out' },
    )
    focusPulseTimer = window.setTimeout(() => {
      focusedSourceId.value = ''
      focusPulseTimer = undefined
      focusPulseAnimation = null
      focusedHalo?.remove()
      focusedHalo = null
    }, SOURCE_FOCUS_DURATION_MS)
    return true
  }

  function notifyUnmapped(): void {
    message.info(t('components.originalPreview.noteNotMapped'))
  }

  watch(
    () => [props.fileId, props.sourceMapFileId] as const,
    cancelFocus,
  )

  function clearPulse(): void {
    focusPulseAnimation?.cancel()
    focusPulseAnimation = null
    focusedHalo?.remove()
    focusedHalo = null
    if (focusPulseTimer !== undefined) window.clearTimeout(focusPulseTimer)
    focusPulseTimer = undefined
    focusedSourceId.value = ''
  }

  function cancelFocus(): void {
    locateGeneration += 1
    clearPulse()
  }

  onUnmounted(cancelFocus)

  return { focusedSourceId, locateSource, notifyUnmapped }
}
