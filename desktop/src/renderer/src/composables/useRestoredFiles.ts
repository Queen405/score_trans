import { notice, errorNotice, type LocalizedMessage } from '../i18n/notice'
import { watch, onUnmounted } from 'vue'
import { useMessage } from 'naive-ui'
import { filesApi } from '../api/files'
import { requireData } from '../api/client'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import type { RestoredFileRefs } from '../utils/historyPageState'
import type { TaskPage } from '../models/workspace'
import { t } from '../i18n'

/** 按当前源页检查文件。切换后返回的缺失报告不能清掉新页刚恢复的原谱和锚点。 */
export function useRestoredFiles(lookup: (id: number) => RestoredFileRefs | undefined) {
  const store = useWorkspaceStore()
  const log = useLogStore()
  const message = useMessage()
  let restoreCheckSeq = 0
  onUnmounted(() => { restoreCheckSeq++ })

  watch(() => store.currentPage?.id, () => {
    restoreCheckSeq++
    const id = store.currentPage?.historyPageId
    const entry = id == null ? undefined : lookup(id)
    if (entry) void validateRestoredBatchFiles([entry])
  }, { flush: 'post' })

  async function validateRestoredBatchFiles(pages: RestoredFileRefs[]): Promise<void> {
    const seq = ++restoreCheckSeq
    const fileIds = pages
      .flatMap((entry) => [
        entry.input_file_id,
        entry.source_document_file_id,
        entry.musicxml_file_id,
        entry.svg_file_id,
        entry.overlay_file_id,
        entry.source_map_file_id,
        entry.omr_file_id,
      ])
      .filter((id): id is string => Boolean(id))
    if (!fileIds.length) return

    try {
      const exists = await requireData(filesApi.existsMany(fileIds))
      if (seq !== restoreCheckSeq) return
      const warnings: LocalizedMessage[] = []
      for (const entry of pages) {
        const patch: Partial<TaskPage> = {}
        if (entry.input_file_id && !exists[entry.input_file_id]) {
          patch.inputFileId = ''
          patch.originalFileId = ''
          patch.originalFileName = ''
          warnings.push({ key: 'convert.history.fileInvalid', params: { filename: entry.input_file_name } })
        }
        if (entry.source_document_file_id && !exists[entry.source_document_file_id]) {
          patch.sourceDocumentFileId = ''
          patch.sourceDocumentName = ''
          patch.sourcePageIndex = -1
          patch.sourceRotation = 0
        }
        if (entry.musicxml_file_id && !exists[entry.musicxml_file_id]) {
          patch.musicxmlFileId = ''
          warnings.push({ key: 'convert.history.musicxmlInvalid', params: { filename: entry.input_file_name } })
        }
        if (entry.svg_file_id && !exists[entry.svg_file_id]) {
          patch.svgFileId = ''
          patch.svgFileIds = []
          warnings.push({ key: 'convert.history.svgInvalid', params: { filename: entry.input_file_name } })
        }
        if (entry.overlay_file_id && !exists[entry.overlay_file_id]) {
          patch.overlayFileId = ''
          warnings.push({ key: 'convert.history.overlayInvalid', params: { filename: entry.input_file_name } })
        }
        if (entry.source_map_file_id && !exists[entry.source_map_file_id]) {
          patch.sourceMapFileId = ''
          patch.textAnchors = []
          patch.deletedSourceIds = []
          warnings.push({ key: 'convert.history.clickmapInvalid', params: { filename: entry.input_file_name } })
        }
        if (entry.omr_file_id && !exists[entry.omr_file_id]) {
          patch.omrFileId = ''
          patch.deletedSourceIds = []
          warnings.push({ key: 'convert.history.omrInvalid', params: { filename: entry.input_file_name } })
        }
        if (Object.keys(patch).length) {
          store.patchPageByHistoryPageId(entry.id, patch)
        }
      }
      if (warnings.length) {
        log.addLog(notice('convert.history.partialInvalid', { warnings }), 'warn')
        message.warning(t('convert.history.partialInvalidMsg', { warnings }))
      }
    } catch (e: unknown) {
      if (seq === restoreCheckSeq) {
        log.addLog(notice('convert.history.validateFailed', { msg: errorNotice(e) }), 'warn')
      }
    }
  }
}
