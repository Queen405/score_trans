import { watch, nextTick } from 'vue'
import { playbackTargets } from '../../utils/playbackNavigation'
import type { usePublicationLinks } from '../usePublicationLinks'

interface PublicationPlaybackOptions {
  svgRoot: () => SVGSVGElement | null
  props: { playbackPosition: { tick: number; onsetTick: number; ppq: number } }
  targetBBox: ReturnType<typeof usePublicationLinks>['targetBBox']
  hasDiagnosticMeasureHighlight: () => boolean
  keepTargetVisible: (target: SVGGraphicsElement) => void
}

/** 播放高亮避开被局部编辑遮住的旧小节。查看诊断时保持用户的位置。 */
export function usePublicationPlayback({
  svgRoot, props, targetBBox, hasDiagnosticMeasureHighlight, keepTargetVisible
}: PublicationPlaybackOptions) {
  function clearPlaybackHighlight(): void {
    svgRoot()?.querySelectorAll('.playback-current, .playback-group-highlight').forEach((node) => {
      node.classList.remove('playback-current')
      if (node.classList.contains('playback-group-highlight')) node.remove()
    })
  }

  function applyPlaybackHighlight(reveal: boolean): void {
    const svg = svgRoot()
    if (!svg) return
    clearPlaybackHighlight()
    const targets = playbackTargets(svg, props.playbackPosition).filter(
      (note) => !note.closest('g[data-measure-key][opacity="0"]'),
    )
    if (!targets.length) return
    targets.forEach((target) => target.classList.add('playback-current'))
    const boxes = targets.map((target) => targetBBox(target, svg)).filter(
      (box): box is { x: number; y: number; width: number; height: number } => box !== null,
    )
    if (!boxes.length) return
    // 按谱表行分别合并高亮范围，保留声部之间的空隙。
    const rows: Array<{ boxes: typeof boxes }> = []
    for (const box of boxes) {
      const row = rows.find((candidate) => candidate.boxes.some((other) =>
        Math.min(box.y + box.height, other.y + other.height) - Math.max(box.y, other.y) > 0,
      ))
      if (row) row.boxes.push(box)
      else rows.push({ boxes: [box] })
    }
    for (const row of rows) {
      const left = Math.min(...row.boxes.map((box) => box.x)) - 3
      const top = Math.min(...row.boxes.map((box) => box.y)) - 3
      const right = Math.max(...row.boxes.map((box) => box.x + box.width)) + 3
      const bottom = Math.max(...row.boxes.map((box) => box.y + box.height)) + 3
      const frame = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
      frame.setAttribute('class', 'playback-group-highlight')
      frame.setAttribute('x', String(left))
      frame.setAttribute('y', String(top))
      frame.setAttribute('width', String(Math.max(1, right - left)))
      frame.setAttribute('height', String(Math.max(1, bottom - top)))
      svg.appendChild(frame)
    }
    if (reveal && !hasDiagnosticMeasureHighlight()) keepTargetVisible(targets[0]!)
  }

  watch(() => props.playbackPosition.onsetTick, () => {
    nextTick(() => applyPlaybackHighlight(true))
  })

  return { clearPlaybackHighlight, applyPlaybackHighlight }
}
