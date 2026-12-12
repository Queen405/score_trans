import { notice } from '../../i18n/notice'
import { ref, nextTick } from 'vue'
import { useWorkspaceStore } from '../../stores/workspace'
import { useLogStore } from '../../stores/log'
import { hasJianpuPageMarkers, parseJianpuPageSections } from '../../utils/jianpuPageSections'
import type { Ref } from 'vue'

interface PageSectionFlashOptions {
  isManualJianpu: Ref<boolean>
}

/** 从当前原谱页定位编辑器中的分页标记，同时检查原谱页和文本段落数量。 */
export function usePageSectionFlash({ isManualJianpu }: PageSectionFlashOptions) {
  const store = useWorkspaceStore()
  const log = useLogStore()

  const flashLine = ref(-1)

  /** 重置行号使同一行可以再次闪烁。 */
  function requestEditorFlash(line: number): void {
    if (line < 0) return
    flashLine.value = -1
    const page = store.currentPage
    void nextTick(() => {
      if (store.currentPage === page) flashLine.value = line
    })
  }

  function flashCurrentPageSection(source: string): void {
    if (isManualJianpu.value) return
    const text = store.currentBatchJianpuText
    if (!hasJianpuPageMarkers(text)) return
    const sections = parseJianpuPageSections(text)
    const batchPages = store.currentBatchPages
    const currentPage = store.currentPage
    const localIdx = currentPage ? batchPages.indexOf(currentPage) : -1

    if (sections.length !== batchPages.length) {
      log.addLog(
        notice('convert.log.sectionMismatch', { source: { key: source }, pages: batchPages.length, sections: sections.length }),
        'warn',
      )
    }
    if (localIdx < 0) return
    const section = sections[localIdx] ?? sections[0]
    if (section && section.markerLineIndex >= 0) {
      requestEditorFlash(section.markerLineIndex)
    }
  }

  return { flashLine, flashCurrentPageSection }
}
