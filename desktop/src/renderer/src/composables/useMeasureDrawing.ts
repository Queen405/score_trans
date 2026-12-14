import { measureRows } from '../utils/measureVoices'
import { measureNoteBaseline } from '../utils/publicationMeasureSvg'
import { isPitchOnlyMeasureEdit, measureBoxKey } from '../utils/measureEdits'
import type { RenderPageMeasureBox } from '../models/types'

function canPatchDigits(box: RenderPageMeasureBox, original: string, draft: string): boolean {
  if ('display_key' in box && box.display_key && box.display_key !== 'auto') return false
  return isPitchOnlyMeasureEdit(original, draft)
}

interface MeasureDrawingOptions {
  svgRoot: () => SVGSVGElement | null
  boxes: () => RenderPageMeasureBox[]
}

function overlayFrame(box: RenderPageMeasureBox, originals: SVGGElement[]): SVGGElement {
  // Leave the surrounding page and its source-link geometry in place. Copy the
  // original outer barlines and measure label instead of importing a miniature
  // score's closing double bar into the middle of this system.
  const overlay = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  overlay.classList.add('measure-inline-preview')
  overlay.setAttribute('data-preview-measure-key', measureBoxKey(box))
  overlay.setAttribute('pointer-events', 'none')
  overlay.setAttribute('aria-hidden', 'true')
  for (const group of originals) {
    for (const node of Array.from(group.children)) {
      if (node.matches('.measure, .measure-no')) overlay.append(node.cloneNode(true))
    }
  }
  return overlay
}

function copyInk(groups: SVGGElement[]): SVGGElement {
  const ink = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  for (const [index, source] of groups.entries()) {
    const group = document.importNode(source, true)
    if (source.getAttribute('data-measure-key')?.endsWith(':0')) group.setAttribute('data-preview-row', '')
    group.removeAttribute('data-measure-key')
    // The SVG includes transparent text for selection. Its font box is not
    // ink and would otherwise shrink the entire draft to fit an invisible glyph.
    group.querySelectorAll('text[opacity="0"]').forEach((text) => text.remove())
    if (index === groups.length - 1 || groups[index + 1]?.getAttribute('data-measure-key')?.endsWith(':0')) {
      group.querySelectorAll('.measure').forEach((line) => line.remove())
    }
    // Retain source locations on the canonical measure, even when a draft
    // temporarily adds or removes notes.
    group.querySelectorAll('.source-anchor').forEach((node) => node.classList.remove('source-anchor'))
    ink.append(group)
  }
  return ink
}

function copyPlayback(ink: SVGGElement, originals: SVGGElement[], keep: boolean): void {
  const originalTicks = keep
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

interface OverlayRow {
  ink: SVGGElement
  slot: RenderPageMeasureBox
  originals: SVGGElement[]
  content: SVGGElement
}

/** Extra voices temporarily share the last available row until explicit repagination. */
function compactExtraVoices(ink: SVGGElement): boolean {
  const rows = Array.from(ink.children) as SVGGElement[]
  if (rows.length < 2 || !rows.every(row => row.hasAttribute('data-preview-row'))) return false
  let bottom: number | undefined
  for (const row of rows) {
    const bounds = row.getBBox()
    const dy = bottom === undefined ? 0 : bottom + 6 - bounds.y
    row.setAttribute('transform', `translate(0 ${dy})`)
    bottom = bounds.y + bounds.height + dy
  }
  return true
}

function fitRow({ ink, slot, originals, content }: OverlayRow) {
  const stacked = compactExtraVoices(ink)
  const bounds = ink.getBBox()
  if (bounds.width <= 0 || bounds.height <= 0) return null
  const inset = Math.min(7, slot.width * .1, slot.height * .1)
  const center = slot.x + slot.width / 2
  let scale = Math.min(1, (slot.width - 2 * inset) / bounds.width, (slot.height - 2 * inset) / bounds.height)
  let targetY = slot.y + slot.height / 2
  let draftY = bounds.y + bounds.height / 2
  const originalBaseline = measureNoteBaseline(originals, content)
  const draftBaseline = measureNoteBaseline(Array.from(ink.children) as SVGGElement[], ink)
  if (!stacked && originalBaseline !== undefined && draftBaseline !== undefined) {
    targetY = originalBaseline
    draftY = draftBaseline
    const above = draftY - bounds.y
    const below = bounds.y + bounds.height - draftY
    if (above > 0 && targetY > slot.y) scale = Math.min(scale, (targetY - slot.y) / above)
    if (below > 0 && targetY < slot.y + slot.height) {
      scale = Math.min(scale, (slot.y + slot.height - targetY) / below)
    }
  }
  return { ink, bounds, scale, center, targetY, draftY }
}

function fitRows(rows: OverlayRow[]): void {
  const fits = rows.map(fitRow).filter(row => row !== null)
  if (!fits.length) return
  // All voices share one horizontal time grid, even if the first note has an accidental.
  const origin = Math.min(...fits.map(row => row.bounds.x))
  const width = Math.max(...fits.map(row => row.bounds.x + row.bounds.width)) - origin
  const scale = Math.min(...fits.map(row => row.scale), ...rows.map(({ slot }) =>
    (slot.width - 2 * Math.min(7, slot.width * .1, slot.height * .1)) / width))
  for (const { ink, center, targetY, draftY } of fits) {
    ink.setAttribute('transform', `translate(${center - width * scale / 2} ${targetY}) scale(${scale}) translate(${-origin} ${-draftY})`)
  }
}

function mountRow(svg: SVGSVGElement, box: RenderPageMeasureBox, groups: SVGGElement[], keep: boolean) {
  const content = svg.querySelector<SVGGElement>('.publication-content')
  const originals = Array.from(content?.querySelectorAll<SVGGElement>(':scope > g[data-measure-key]') ?? [])
    .filter((group) => group.getAttribute('data-measure-key') === measureBoxKey(box))
  const slot = box
  if (!content || !originals.length || !slot || slot.width <= 0 || slot.height <= 0) return null
  const overlay = overlayFrame(box, originals)
  const ink = copyInk(groups)
  copyPlayback(ink, originals, keep)
  overlay.append(ink)
  originals[0]!.before(overlay)
  const visibility = originals.map((group) => group.getAttribute('opacity'))
  originals.forEach((group) => group.setAttribute('opacity', '0'))
  const undo = () => {
    overlay.remove()
    originals.forEach((group, index) => {
      const value = visibility[index]
      if (value == null) group.removeAttribute('opacity')
      else group.setAttribute('opacity', value)
    })
  }
  return { slot, ink, originals, content, undo }
}

/** 只替换当前小节的绘图。保留原小节线、周围小节与来源坐标，撤销时还原同一批节点。 */
export function useMeasureDrawing({ svgRoot, boxes }: MeasureDrawingOptions) {
  function replaceMeasureDrawing(
    box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement | null,
  ): (() => void) | null {
    const svg = svgRoot()
    if (!svg) return null
    const rows = measureRows(boxes(), box)
    if (preview && rows.length === 1) {
      const undo = patchSimplePitchEdit(box, original, draft, preview)
      if (undo) return undo
    }
    const groups = Array.from(preview?.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]') ?? [])
    const mounted = rows.map((row, i) => {
      const local = groups.filter(group => {
        const part = Number(group.getAttribute('data-measure-key')?.split(':')[0])
        return Math.min(part, rows.length - 1) === i
      })
      return mountRow(svg, row, local, isPitchOnlyMeasureEdit(original, draft))
    }).filter(row => row !== null)
    fitRows(mounted)
    return () => mounted.forEach(row => row.undo())
  }

  function patchSimplePitchEdit(
    box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement,
  ): (() => void) | null {
    const svg = svgRoot()
    if (!svg || !canPatchDigits(box, original, draft)) return null
    const groups = Array.from(svg.querySelectorAll('g[data-measure-key]'))
      .filter((group) => group.getAttribute('data-measure-key') === measureBoxKey(box))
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

  return { replaceMeasureDrawing, measureKey: measureBoxKey }
}
