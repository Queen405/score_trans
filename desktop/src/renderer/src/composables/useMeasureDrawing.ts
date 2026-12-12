import { measureNoteBaseline } from '../utils/publicationMeasureSvg'
import { isPitchOnlyMeasureEdit } from '../utils/measureEdits'
import type { RenderPageMeasureBox } from '../models/types'

interface MeasureDrawingOptions {
  svgRoot: () => SVGSVGElement | null
}


/** 只替换当前小节的绘图。保留原小节线、周围小节与来源坐标，撤销时还原同一批节点。 */
export function useMeasureDrawing({ svgRoot }: MeasureDrawingOptions) {
  function replaceMeasureDrawing(
    box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement | null,
  ): (() => void) | null {
    const svg = svgRoot()
    if (!svg) return null
    if (preview) {
      const undo = patchSimplePitchEdit(box, original, draft, preview)
      if (undo) return undo
    }
    const content = svg.querySelector<SVGGElement>('.publication-content')
    const originals = Array.from(content?.querySelectorAll<SVGGElement>(':scope > g[data-measure-key]') ?? [])
      .filter((group) => group.getAttribute('data-measure-key') === measureKey(box))
    const slot = box
    if (!content || !originals.length || !slot || slot.width <= 0 || slot.height <= 0) return null

    // Leave the surrounding page and its source-link geometry in place. Copy the
    // original outer barlines and measure label instead of importing a miniature
    // score's closing double bar into the middle of this system.
    const overlay = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    overlay.classList.add('measure-inline-preview')
    overlay.setAttribute('data-preview-measure-key', measureKey(box))
    overlay.setAttribute('pointer-events', 'none')
    overlay.setAttribute('aria-hidden', 'true')
    for (const group of originals) {
      for (const node of Array.from(group.children)) {
        if (node.matches('.measure, .measure-no')) overlay.append(node.cloneNode(true))
      }
    }
    const ink = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    if (preview) {
      const groups = Array.from(preview.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]'))
      for (const [index, source] of groups.entries()) {
        const group = document.importNode(source, true)
        group.removeAttribute('data-measure-key')
        // The SVG includes transparent text for selection. Its font box is not
        // ink and would otherwise shrink the entire draft to fit an invisible glyph.
        group.querySelectorAll('text[opacity="0"]').forEach((text) => text.remove())
        if (index === groups.length - 1) group.querySelectorAll('.measure').forEach((line) => line.remove())
        // Retain source locations on the canonical measure, even when a draft
        // temporarily adds or removes notes.
        group.querySelectorAll('.source-anchor').forEach((node) => node.classList.remove('source-anchor'))
        ink.append(group)
      }
      const originalTicks = isPitchOnlyMeasureEdit(original, draft)
        ? originals.flatMap((group) => Array.from(group.querySelectorAll('.playback-note'), (note) =>
          note.getAttribute('data-playback-tick')))
        : []
      const draftNotes = [...ink.querySelectorAll('.playback-note')]
      draftNotes.forEach((note, index) => {
        const tick = originalTicks.length === draftNotes.length ? originalTicks[index] : null
        if (tick != null) note.setAttribute('data-playback-tick', tick)
        else note.classList.remove('playback-note')
      })
    }
    overlay.append(ink)
    originals[0]!.before(overlay)
    if (ink.childElementCount) {
      const bounds = ink.getBBox()
      if (bounds.width > 0 && bounds.height > 0) {
        const inset = Math.min(7, slot.width * .1, slot.height * .1)
        const left = slot.x + inset
        let scale = Math.min(1, (slot.width - 2 * inset) / bounds.width, (slot.height - 2 * inset) / bounds.height)
        let targetY = slot.y + slot.height / 2
        let draftY = bounds.y + bounds.height / 2
        const originalBaseline = measureNoteBaseline(originals, content)
        const draftBaseline = measureNoteBaseline(Array.from(ink.children) as SVGGElement[], ink)
        if (originalBaseline !== undefined && draftBaseline !== undefined) {
          targetY = originalBaseline
          draftY = draftBaseline
          const above = draftY - bounds.y
          const below = bounds.y + bounds.height - draftY
          if (above > 0 && targetY > slot.y) scale = Math.min(scale, (targetY - slot.y) / above)
          if (below > 0 && targetY < slot.y + slot.height) {
            scale = Math.min(scale, (slot.y + slot.height - targetY) / below)
          }
        }
        ink.setAttribute('transform', `translate(${left} ${targetY}) scale(${scale}) translate(${-bounds.x} ${-draftY})`)
      }
    }
    const visibility = originals.map((group) => group.getAttribute('opacity'))
    originals.forEach((group) => group.setAttribute('opacity', '0'))
    return () => {
      overlay.remove()
      originals.forEach((group, index) => {
        const value = visibility[index]
        if (value == null) group.removeAttribute('opacity')
        else group.setAttribute('opacity', value)
      })
    }
  }

  function patchSimplePitchEdit(
    box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement,
  ): (() => void) | null {
    const svg = svgRoot()
    if (!svg || !isPitchOnlyMeasureEdit(original, draft)) return null
    const groups = Array.from(svg.querySelectorAll('g[data-measure-key]'))
      .filter((group) => group.getAttribute('data-measure-key') === measureKey(box))
    const group = groups[0]
    if (groups.length !== 1 || !group || group.querySelector('.tie, .slur, .slide, .accidental')) return null
    const oldDigits = original.match(/[1-7]/g) ?? []
    const newDigits = draft.match(/[1-7]/g) ?? []
    const notes = [...group.querySelectorAll<SVGGElement>('g.playback-note > g.note')]
    if (!notes.length || notes.length !== oldDigits.length) return null
    const edits: Array<{
      note: SVGGElement
      path: SVGPathElement
      digit: string
      next: string
      before: string
      transform: string | null
      index: number
    }> = []
    for (const [index, note] of notes.entries()) {
      if (oldDigits[index] === newDigits[index]) continue
      const path = note.querySelector<SVGPathElement>('path')
      const digit = newDigits[index]!
      const glyph = preview.querySelector<SVGPathElement>(`g.note[aria-label="${digit}"] > path`)
      const before = path?.getAttribute('d')
      const next = glyph?.getAttribute('d')
      if (!path || !before || !next) return null
      edits.push({ note, path, before, next, digit, index, transform: path.getAttribute('transform') })
    }
    const undo = () => edits.forEach(({ note, path, before, index, transform }) => {
      path.setAttribute('d', before)
      if (transform === null) path.removeAttribute('transform')
      else path.setAttribute('transform', transform)
      note.setAttribute('aria-label', oldDigits[index]!)
    })
    for (const { note, path, next, digit, transform } of edits) {
      const before = path.getBBox()
      path.setAttribute('d', next)
      const after = path.getBBox()
      const scaleX = before.width / after.width
      const scaleY = before.height / after.height
      if (scaleX < .65 || scaleX > 1.55 || scaleY < .85 || scaleY > 1.15
        || !Number.isFinite(scaleX) || !Number.isFinite(scaleY)) {
        undo()
        return null
      }
      // Fit the new outline inside the old ink slot. Staff positions, stems,
      // duration marks and the original source hit area remain fixed.
      const x = before.x - after.x * scaleX
      const y = before.y - after.y * scaleY
      path.setAttribute('transform', `${transform ?? ''} translate(${x} ${y}) scale(${scaleX} ${scaleY})`.trim())
      note.setAttribute('aria-label', digit)
    }
    return undo
  }

  function measureKey(box: RenderPageMeasureBox): string {
    return `${box.part_index}:${box.index}`
  }

  return { replaceMeasureDrawing, measureKey }
}
