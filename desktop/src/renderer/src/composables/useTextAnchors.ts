import { useWorkspaceStore } from '../stores/workspace'
import type { TaskPage } from '../models/workspace'
import { parseJianpuPageSections, jianpuPageSectionBodyOffset } from '../utils/jianpuPageSections'
import { reconcileRekeyedTextAnchors, reconcileTextAnchors, type RekeySpanMapping } from '../utils/textAnchorTracking'

export interface RekeyAppliedPayload {
  before: string
  after: string
  anchorMapping: RekeySpanMapping[] | null
}
/** 按源页同步正文与来源区间。换调使用语义映射，手工修改按字符差异调整。 */
export function useTextAnchors() {
  const store = useWorkspaceStore()

  function updateTextAnchorsAfterEdit(previous: string, current: string): void {
    for (const [pageId, anchors] of textAnchorEdits(previous, current)) {
      store.patchPageById(pageId, { textAnchors: anchors })
    }
  }

  function textAnchorEdits(previous: string, current: string) {
    const updates = new Map<string, TaskPage['textAnchors']>()
    if (store.currentBatchId === null) return updates
    let previousSections
    let currentSections
    try {
      previousSections = parseJianpuPageSections(previous)
      currentSections = parseJianpuPageSections(current)
    } catch {
      store.currentBatchPages.forEach((page) => {
        updates.set(page.id, page.textAnchors.map((anchor) => ({ ...anchor, valid: false })))
      })
      return updates
    }
    store.currentBatchPages.forEach((page, index) => {
      const previousSection = previousSections.find((section) => section.pageIndex === index)
        ?? previousSections[index]
      const currentSection = currentSections.find((section) => section.pageIndex === index)
        ?? currentSections[index]
      if (!previousSection || !currentSection) {
        updates.set(page.id, page.textAnchors.map((anchor) => ({ ...anchor, valid: false })))
        return
      }
      if (!page.textAnchorBaselineAnchors.length) return
      if (previousSection.body === currentSection.body) return
      const update = reconcileTextAnchors(
        page.textAnchorBaselineText,
        currentSection.body,
        page.textAnchorBaselineAnchors,
        page.textAnchors,
      )
      updates.set(page.id, update.anchors)
    })
    return updates
  }

  function updateTextAnchorsAfterRekey(payload: RekeyAppliedPayload): void {
    if (store.currentBatchId === null) return
    const mappings = payload.anchorMapping
    if (!mappings?.length) {
      updateTextAnchorsAfterEdit(payload.before, payload.after)
      refreshRekeyBaselines(payload.after)
      return
    }

    let beforeSections
    let afterSections
    try {
      beforeSections = parseJianpuPageSections(payload.before)
      afterSections = parseJianpuPageSections(payload.after)
    } catch {
      updateTextAnchorsAfterEdit(payload.before, payload.after)
      refreshRekeyBaselines(payload.after)
      return
    }

    store.currentBatchPages.forEach((page, index) => {
      const beforeSection = beforeSections.find((section) => section.pageIndex === index)
        ?? beforeSections[index]
      const afterSection = afterSections.find((section) => section.pageIndex === index)
        ?? afterSections[index]
      if (!beforeSection || !afterSection) {
        store.patchPageById(page.id, {
          textAnchors: page.textAnchors.map((anchor) => ({ ...anchor, valid: false })),
        })
        return
      }

      const beforeOffset = jianpuPageSectionBodyOffset(
        payload.before,
        beforeSections,
        beforeSections.indexOf(beforeSection),
      )
      const afterOffset = jianpuPageSectionBodyOffset(
        payload.after,
        afterSections,
        afterSections.indexOf(afterSection),
      )
      const globalAnchors = page.textAnchors.map((anchor) => ({
        ...anchor,
        start_utf16: anchor.start_utf16 + beforeOffset,
        end_utf16: anchor.end_utf16 + beforeOffset,
      }))
      const update = reconcileRekeyedTextAnchors(globalAnchors, mappings)
      const localAnchors = update.anchors.map((anchor) => ({
        ...anchor,
        start_utf16: Math.max(0, anchor.start_utf16 - afterOffset),
        end_utf16: Math.max(0, anchor.end_utf16 - afterOffset),
      }))
      store.patchPageById(page.id, {
        textAnchors: localAnchors,
        textAnchorBaselineText: afterSection.body,
        textAnchorBaselineAnchors: localAnchors.map((anchor) => ({ ...anchor })),
      })
    })
  }

  function refreshRekeyBaselines(text: string): void {
    if (store.currentBatchId === null) return
    let sections
    try {
      sections = parseJianpuPageSections(text)
    } catch {
      return
    }
    store.currentBatchPages.forEach((page, index) => {
      const section = sections.find((item) => item.pageIndex === index) ?? sections[index]
      if (!section) return
      store.patchPageById(page.id, {
        textAnchorBaselineText: section.body,
        textAnchorBaselineAnchors: page.textAnchors.map((anchor) => ({ ...anchor })),
      })
    })
  }

  return { updateTextAnchorsAfterEdit, updateTextAnchorsAfterRekey }
}
