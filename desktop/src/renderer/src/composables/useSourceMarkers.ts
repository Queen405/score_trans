import type { CorrectableEntityDTO } from '../models/types'
import { computed, ref, watch } from 'vue'
import { fetchFileBlob } from '../api/client'
export type SourceMarkerProps = {
  fileId: string
  fileName: string
  sourceDocumentFileId?: string
  sourceDocumentName?: string
  sourcePageIndex?: number
  sourceRotation?: 0 | 90 | 180 | 270
  overlayFileId?: string
  liveOverlay?: { taskId: string; eventId: number }
  sourceMapFileId?: string
  clickableSourceIds?: string[]
  mappedSourceIds?: string[]
  busy?: boolean
  selectedSourceId?: string
  editable?: boolean
  entities?: CorrectableEntityDTO[]
  appliedCandidateSelections?: Record<string, string>
  suspiciousGlyphs?: import('../models/types').SuspiciousGlyphDTO[]
  selectedGlyphId?: string
  deletedEntityIds?: Set<string>
  appliedDeletedSourceIds?: string[]
  entityWidth?: number
  entityHeight?: number
}
interface SourceMarkersOptions {
  props: SourceMarkerProps
}

interface SourceElement {
  source_id: string
  hit_path: string
  shape?: string | null
  inspection?: boolean
  bounds?: { x: number; y: number; width: number; height: number }
}

interface SourceMapSheet {
  width: number
  height: number
  elements: SourceElement[]
  inspections?: SourceElement[]
  glyphs?: { glyph_id: string; hit_path: string; suspicious?: boolean }[]
}

export interface SourceMap {
  recognizer?: string
  version: number
  sheets: SourceMapSheet[]
}
/** 在原谱坐标系计算已识别、待恢复与漏识别符号的命中范围。 */
export function useSourceMarkers({ props }: SourceMarkersOptions) {
  const sourceMap = usePageSourceMap(props)
  const sourceSheet = computed(() => sourceMap.value?.sheets?.[0] ?? null)
  const clickableSourceIdSet = computed(() => new Set(props.clickableSourceIds ?? []))
  const mappedSourceIdSet = computed(() => new Set(props.mappedSourceIds ?? []))
  const appliedDeletedSourceIdSet = computed(() => new Set(props.appliedDeletedSourceIds ?? []))
  const deletedMarkElements = computed(() => {
    const deletedIds = new Set([
      ...appliedDeletedSourceIdSet.value,
      ...(props.deletedEntityIds ?? []),
    ])
    return [
      ...(sourceSheet.value?.elements ?? [])
        .filter((element) => deletedIds.has(element.source_id))
        .map((element) => ({ source_id: element.source_id, hit_path: element.hit_path })),
      ...(sourceSheet.value?.glyphs ?? [])
        .filter((glyph) => glyph.suspicious && deletedIds.has(glyph.glyph_id))
        .map((glyph) => ({ source_id: glyph.glyph_id, hit_path: glyph.hit_path })),
      ...(props.suspiciousGlyphs ?? [])
        .filter((glyph) => deletedIds.has(glyph.glyph_id))
        .map((glyph) => ({ source_id: glyph.glyph_id, hit_path: glyph.hit_path })),
    ].filter((item, index, items) => (
      items.findIndex((candidate) => candidate.source_id === item.source_id) === index
    ))
  })
  // 未识别字形：编辑模式下全部可见（可点选/撤销），
  // 非编辑模式只保留选过候选的，避免整页碎片抢点击。
  const visibleSuspiciousGlyphs = computed(() => {
    const glyphs = props.suspiciousGlyphs ?? []
    if (props.editable) return glyphs
    const applied = props.appliedCandidateSelections ?? {}
    return glyphs.filter((glyph) => glyph.glyph_id in applied)
  })

  const clickableElements = computed(() => markerTargets(
    props, sourceSheet.value, clickableSourceIdSet.value, appliedDeletedSourceIdSet.value,
  ))
  const copista = computed(() => sourceMap.value?.recognizer === 'copista')
  const hitLayers = computed(() => markerLayers(
    clickableElements.value, copista.value, props.editable ? [] : sourceSheet.value?.inspections,
  ))
  function isElementDeleted(sourceId: string): boolean {
    return appliedDeletedSourceIdSet.value.has(sourceId)
      || Boolean(props.deletedEntityIds?.has(sourceId))
  }

  /** 已写入 MusicXML 的删除，又被重新点亮：等待再次应用即可恢复。 */
  function isPendingRestore(sourceId: string): boolean {
    return appliedDeletedSourceIdSet.value.has(sourceId)
      && !props.deletedEntityIds?.has(sourceId)
  }

  const disabledElements = computed(() => {
    return sourceSheet.value?.elements.filter(
      (element) => (
        !mappedSourceIdSet.value.has(element.source_id)
        && !clickableSourceIdSet.value.has(element.source_id)
        && !appliedDeletedSourceIdSet.value.has(element.source_id)
        && !isUnanchoredByDesign(element)
      ),
    ) ?? []
  })

  const entitySheetWidth = computed(() => props.entityWidth || sourceSheet.value?.width || 0)
  const entitySheetHeight = computed(() => props.entityHeight || sourceSheet.value?.height || 0)
  const correctedOverlayEntities = useCorrectedOverlay(props)

  return {
    sourceSheet, deletedMarkElements, visibleSuspiciousGlyphs,
    hitLayers, copista, isElementDeleted, isPendingRestore, disabledElements,
    entitySheetWidth, entitySheetHeight, correctedOverlayEntities,
  }
}

function usePageSourceMap(props: SourceMarkerProps) {
  const sourceMap = ref<SourceMap | null>(null)
  // 读取 Blob 文本也会让出执行权。校验时必须仍属于当前原谱页。
  watch(
    () => props.sourceMapFileId ?? '',
    async (fileId, _previous, onCleanup) => {
      sourceMap.value = null
      if (!fileId) return
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const result = await fetchFileBlob(fileId, controller.signal)
      if (controller.signal.aborted || result.error) return
      try {
        const text = await result.data.text()
        if (controller.signal.aborted) return
        const parsed = JSON.parse(text) as SourceMap
        if (parsed.version === 3 && Array.isArray(parsed.sheets)) sourceMap.value = parsed
      } catch {
        // 无效的映射不影响原图浏览。
      }
    },
    { immediate: true },
  )
  return sourceMap
}

function useCorrectedOverlay(props: SourceMarkerProps) {
  return computed(() => Object.entries(props.appliedCandidateSelections ?? {})
    .flatMap(([sourceId, shape]) => {
      const entity = props.entities?.find((item) => item.source_id === sourceId)
      // 与当前识别形状相同就没有预览的必要（例如把候选改回原形状）
      if (entity && entity.shape === shape) return []
      if (entity && entity.bounds_w > 0 && entity.bounds_h > 0 && entity.hit_path) {
        return [{
          key: sourceId,
          shape,
          x: entity.bounds_x,
          y: entity.bounds_y,
          width: entity.bounds_w,
          height: entity.bounds_h,
          hitPath: entity.hit_path,
          grade: entity.grade,
        }]
      }
      const glyph = props.suspiciousGlyphs?.find((item) => item.glyph_id === sourceId)
      return glyph && glyph.bounds_w > 0 && glyph.bounds_h > 0 && glyph.hit_path
        ? [{
            key: sourceId,
            shape,
            x: glyph.bounds_x,
            y: glyph.bounds_y,
            width: glyph.bounds_w,
            height: glyph.bounds_h,
            hitPath: glyph.hit_path,
            grade: glyph.grade,
          }]
        : []
    }))
}

// 与后端 domain/reconciliation.py 的 _UNANCHORED_BY_DESIGN_PREFIXES 对齐：
// 谱号/调号/拍号/连音数字等结构符号设计上就没有简谱锚点，
// 不应渲染为 disabled 命中区（避免点击时弹出误导性的"未识别"提示）。
const UNANCHORED_SHAPE_PREFIXES = ['KEY_', 'TIME_', 'TUPLET_'] as const

function isUnanchoredByDesign(element: SourceElement): boolean {
  const shape = element.shape
  if (!shape) return true
  if (shape.includes('CLEF')) return true
  return UNANCHORED_SHAPE_PREFIXES.some((prefix) => shape.startsWith(prefix))
}

export function markerTargets(
  props: SourceMarkerProps,
  sheet: SourceMapSheet | null,
  clickableIds: Set<string>,
  deletedIds: Set<string>,
): SourceElement[] {
  const entities = props.editable ? props.entities ?? [] : []
  const editableIds = new Set(entities.map((entity) => entity.source_id))
  const inspections = props.editable ? entities.flatMap((entity) =>
    entity.tag === 'inspection' && entity.hit_path
      ? [{ source_id: entity.source_id, hit_path: entity.hit_path, inspection: true }]
      : [],
  ) : []
  const linked = sheet?.elements.filter((element) => {
    const mapped = clickableIds.has(element.source_id)
      || editableIds.has(element.source_id)
    if (!mapped) return false
    // 已应用的删除在编辑模式下必须保留命中区，否则无法再点回来恢复
    if (deletedIds.has(element.source_id)) return props.editable
    return true
  }) ?? []
  return [...inspections, ...linked]
}

const spans = new Set(['SLUR', 'TIE', 'CRESCENDO', 'DIMINUENDO'])

/** SVG 后绘制者先命中。只读墨迹隔开长线和独立记号，避免点击穿透。 */
export function markerLayers(elements: SourceElement[], copista: boolean, passive: SourceElement[] = []) {
  if (!copista) return [{ mask: '', marks: elements }]
  const lines: SourceElement[] = []
  const symbols: SourceElement[] = []
  for (const element of elements) {
    if (!element.hit_path) continue
    if (spans.has(element.shape ?? '')) lines.push(element)
    else symbols.push(element)
  }
  return [
    { mask: '', marks: lines },
    { mask: passive.map(mark => mark.hit_path).join(''), marks: symbols },
  ]
}
