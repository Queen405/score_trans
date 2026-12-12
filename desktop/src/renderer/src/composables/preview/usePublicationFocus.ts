import { nextTick, onUnmounted } from 'vue'
import type { useZoomPan } from '../useZoomPan'
import type { LatestAsyncGate } from '../../utils/latestAsyncGate'
import type { SourceHitBox } from '../../utils/sourceAnchorSelection'
import type { usePublicationLinks } from '../usePublicationLinks'
import type { Ref } from 'vue'

interface PublicationFocusOptions {
  svgRoot: () => SVGSVGElement | null
  svgLoadGate: LatestAsyncGate
  sourceIdsOf: ReturnType<typeof usePublicationLinks>['sourceIdsOf']
  containerRef: Ref<HTMLElement | undefined>
  targetBBox: ReturnType<typeof usePublicationLinks>['targetBBox']
  zp: ReturnType<typeof useZoomPan>
}

/** 等待目标页挂载后定位音符和连线，将目标移入视口并分别标记各个来源。 */
export function usePublicationFocus({
  svgRoot, svgLoadGate, sourceIdsOf, containerRef, targetBBox, zp
}: PublicationFocusOptions) {
  let flashTimer: ReturnType<typeof setTimeout> | undefined
  onUnmounted(() => clearTimeout(flashTimer))

  async function highlightSource(sourceId: string): Promise<boolean> {
    if (!(await svgLoadGate.waitForLatest())) return false
    await nextTick()
    if (!(await svgLoadGate.waitForLatest())) return false
    const svg = svgRoot()
    if (!svg || !sourceId) return false

    svg.querySelectorAll(".source-current").forEach((node) => {
      node.classList.remove("source-current")
    })

    const roleSelector = "[data-source-role=note], [data-source-role=rest], [data-source-role=octave-dot], [data-source-role=tie], [data-source-role=slur]"

    const anchors = Array.from(
      svg.querySelectorAll<SVGGraphicsElement>(".source-anchor"),
    ).filter((element) => sourceIdsOf(element).includes(sourceId))
    const targets: SVGGraphicsElement[] = []
    for (const anchor of anchors) {
      const notes = Array.from(anchor.children).filter(
        (child): child is SVGGraphicsElement => (
          child instanceof SVGGraphicsElement
          && child.getAttribute("data-source-role") === "note"
        ),
      )
      const roleIds = (anchor.getAttribute("data-source-role-note") ?? "")
        .split(/\s+/)
        .filter(Boolean)
      // 和弦的来源顺序与各音级纵向排列一致，可精确定位其中一个音。
      const exactNote = notes.length > 1 && roleIds.length === notes.length
        ? notes[roleIds.indexOf(sourceId)]
        : undefined
      const descendants = Array.from(
        anchor.querySelectorAll<SVGGraphicsElement>(roleSelector),
      ).filter((element) => sourceIdsOf(element).includes(sourceId))
      const filtered = exactNote
        ? descendants.filter((element) => (
          element === exactNote
          || element.getAttribute("data-source-role") !== "note"
        ))
        : descendants
      targets.push(...filtered)
    }
    // 连线在音符组外单独绘制，也需要匹配其来源。
    for (const element of svg.querySelectorAll<SVGGraphicsElement>(roleSelector)) {
      const role = element.getAttribute("data-source-role")
      if (
        (role === "tie" || role === "slur")
        && sourceIdsOf(element).includes(sourceId)
      ) {
        targets.push(element)
      }
    }
    const resolvedTargets = targets.length ? [...new Set(targets)] : anchors
    if (!resolvedTargets.length) return false

    resolvedTargets.forEach((target) => target.classList.add("source-current"))
    keepTargetVisible(resolvedTargets[0]!)
    flashTargets(resolvedTargets)
    return true
  }
  function keepTargetVisible(target: SVGGraphicsElement, keepVisiblePosition = false): void {
    const viewport = containerRef.value
    const svg = svgRoot()
    if (!viewport || !svg) return
    const box = targetBBox(target, svg)
    if (!box) return

    const margin = 32
    const scale = zp.scale.value
    const vw = viewport.clientWidth
    const vh = viewport.clientHeight
    const left = zp.tx.value + box.x * scale
    const right = zp.tx.value + (box.x + box.width) * scale
    const top = zp.ty.value + box.y * scale
    const bottom = zp.ty.value + (box.y + box.height) * scale
    if (keepVisiblePosition && left >= 0 && top >= 0 && right <= vw && bottom <= vh) return
    const targetW = right - left
    const targetH = bottom - top
    const availW = vw - 2 * margin
    const availH = vh - 2 * margin

    if (targetW <= availW) {
      if (left < margin) {
        zp.tx.value += margin - left
      } else if (right > vw - margin) {
        zp.tx.value -= right - (vw - margin)
      }
    } else {
      zp.tx.value += (vw - targetW) / 2 - left
    }

    if (targetH <= availH) {
      if (top < margin) {
        zp.ty.value += margin - top
      } else if (bottom > vh - margin) {
        zp.ty.value -= bottom - (vh - margin)
      }
    } else {
      zp.ty.value += (vh - targetH) / 2 - top
    }

    zp.applyTransform()
  }

  function flashTargets(targets: SVGGraphicsElement[]): void {
    const svg = svgRoot()
    if (!svg || !targets.length) return
    const boxes = targets
      .map((target) => targetBBox(target, svg))
      .filter((box): box is SourceHitBox => !!box)
    flashBoxes(boxes)
  }

  function flashBoxes(boxes: SourceHitBox[]): void {
    const svg = svgRoot()
    if (!svg) return
    if (!boxes.length) return
    // 同一来源可能出现在多个位置，连线两端分别绘制高亮框。
    const pad = 1
    svg.querySelectorAll(".source-flash-overlay").forEach((node) => node.remove())
    for (const box of boxes) {
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect")
      rect.setAttribute("class", "source-flash-overlay")
      rect.setAttribute("x", String(box.x - pad))
      rect.setAttribute("y", String(box.y - pad))
      rect.setAttribute("width", String(box.width + pad * 2))
      rect.setAttribute("height", String(box.height + pad * 2))
      svg.appendChild(rect)
      rect.addEventListener('animationend', () => rect.remove(), { once: true })
    }
    clearTimeout(flashTimer)
    flashTimer = setTimeout(() => {
      svg.querySelectorAll('.source-flash-overlay').forEach(node => node.remove())
    }, 1300)
  }

  return { highlightSource, keepTargetVisible }
}
