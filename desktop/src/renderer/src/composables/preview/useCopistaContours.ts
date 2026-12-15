import { computed, shallowRef, watch, type Ref } from 'vue'
import { inkContour, overlayRuns } from '../../utils/copistaContour'
import type { SourceMap } from '../useSourceMarkers'

type Sheet = SourceMap['sheets'][number]
type Mark = Sheet['elements'][number]

function isBox(mark: Mark) {
  return mark.bounds && /^(NOTEHEAD_|WHOLE_NOTE|.*_REST$)/.test(mark.shape ?? '')
    && /^M[^M]+Z$/.test(mark.hit_path)
}

/** 旧识别记录只有检测框。从同页最终叠加图中读取框内绿色墨迹，不改写来源文件。 */
async function recoverBoxes(url: string, sheet: Sheet, boxes: Mark[]) {
  const image = new Image()
  image.src = url
  await image.decode()
  const paths = new Map<string, string>()
  if (image.naturalWidth !== sheet.width || image.naturalHeight !== sheet.height) return paths
  const canvas = document.createElement('canvas')
  canvas.width = sheet.width
  canvas.height = sheet.height
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return paths
  ctx.drawImage(image, 0, 0)
  for (const { source_id, bounds } of boxes) {
    if (!bounds) continue
    const x = Math.max(0, Math.round(bounds.x))
    const y = Math.max(0, Math.round(bounds.y))
    const w = Math.min(sheet.width, Math.round(bounds.x + bounds.width) + 1) - x
    const h = Math.min(sheet.height, Math.round(bounds.y + bounds.height) + 1) - y
    if (w <= 0 || h <= 0) continue
    const runs = overlayRuns(ctx.getImageData(x, y, w, h), x, y)
    if (runs) paths.set(source_id, runs)
  }
  return paths
}

export function useCopistaContours(sheet: Ref<Sheet | null>, url: Ref<string>) {
  const recovered = shallowRef(new Map<string, string>())
  watch([sheet, url], async ([page, src], _, onCleanup) => {
    recovered.value = new Map()
    if (!page || !src) return
    const boxes = page.elements.filter(isBox)
    if (!boxes.length) return
    let active = true
    onCleanup(() => { active = false })
    try {
      const runs = await recoverBoxes(src, page, boxes)
      if (active) recovered.value = runs
    } catch (error) {
      if (active) console.warn('无法读取原谱叠加图轮廓', error)
    }
  }, { immediate: true })
  const paths = computed(() => {
    const page = sheet.value
    const result = new Map<string, string>()
    if (page) {
      for (const mark of [...page.elements, ...(page.inspections ?? [])]) {
        result.set(mark.source_id, inkContour(recovered.value.get(mark.source_id) ?? mark.hit_path))
      }
    }
    return result
  })
  return { recovered, paths }
}
