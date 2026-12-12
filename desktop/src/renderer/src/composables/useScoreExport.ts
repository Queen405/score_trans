import { notice, errorNotice } from '../i18n/notice'
import { ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { exportApi } from '../api/export'
import { fetchFileBlob, requireData, ApiError } from '../api/client'
import { isRenderAborted } from '../utils/renderAbort'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import type { Ref } from 'vue'

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  try {
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
  } finally {
    URL.revokeObjectURL(url)
  }
}

function useExportDestination() {
  const settings = useSettingsStore()
  const message = useMessage()
  return async function saveFile(fileId: string, filename: string): Promise<void> {
    const dir = settings.outputDir?.trim()
    const api = window.api
    const blob = await requireData(fetchFileBlob(fileId))
    if (!dir || !api.saveExportFile) {
      downloadBlob(blob, filename)
      return
    }
    const savedPath = await api.saveExportFile({ buffer: await blob.arrayBuffer() }, dir, filename)
    message.success(t('convert.message.savedTo', { path: savedPath }))
    if (api.openFolder) {
      await api.openFolder(dir)
    }
  }
}

interface ScoreExportOptions {
  isRenderingFinal: Ref<boolean>
  flushPendingEdits: () => Promise<boolean>
  errorLine: Ref<number>
  jianpuText: Ref<string>
  renderExportSvgIds: () => Promise<string[]>
  finalRenderPageIndex: Ref<number>
  handleJianpuOutputBlocked: (action: 'export', error: unknown) => boolean
  extractErrorLine: (error: unknown) => number
}

/** 导出前提交未决编辑。图片与 PDF 等待出版校验，MusicXML 和 MIDI 使用同一份当前正文。 */
export function useScoreExport({
  isRenderingFinal, flushPendingEdits, errorLine, jianpuText, renderExportSvgIds,
  finalRenderPageIndex, handleJianpuOutputBlocked, extractErrorLine,
}: ScoreExportOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()
  const saveFile = useExportDestination()

  const exportFormats = { pdf: 'PDF', png: 'PNG', mid: 'MIDI', musicxml: 'MusicXML' }
  const formatOptions = Object.entries(exportFormats).map(([key, label]) => ({ key, label }))
  const exportFormat = ref<keyof typeof exportFormats>('pdf')
  const exportMenuOpen = ref(false)

  async function exportScore(): Promise<void> {
    if (store.isBusy || isRenderingFinal.value) return
    // Reserve this export before an asynchronous transpose or measure edit can yield.
    const format = exportFormat.value
    const batchId = store.currentBatchId
    store.setBusy(true)
    errorLine.value = -1
    try {
      if (!(await flushPendingEdits()) || store.currentBatchId !== batchId) return
      const filename = `${store.currentBatchLabel}.${format}`
      if (format === 'mid' || format === 'musicxml') {
        const result = await exportNotation(format, filename)
        await saveFile(result.file_id, filename)
      } else {
        await exportPages(format, filename)
      }
      log.addLog(notice('convert.message.exportDoneLog', { filename }))
      message.success(t('convert.message.exportDone'))
    } catch (e: unknown) {
      if (isRenderAborted(e)) return
      const raw = errorNotice(e)
      if (handleJianpuOutputBlocked('export', e)) return
      errorLine.value = extractErrorLine(e)
      log.addError(notice('convert.message.exportFailed', { msg: raw }))
      message.error(present(raw))
    } finally {
      store.setBusy(false)
    }
  }

  async function exportNotation(format: 'mid' | 'musicxml', filename: string) {
    const text = jianpuText.value
    const title = t('convert.exportTitle')
    if (text.trim()) {
      const request = { jianpu_text: text, filename, title }
      return format === 'mid'
        ? requireData(exportApi.exportMidiText(request))
        : requireData(exportApi.exportMusicXmlText(request))
    }
    const ids = store.currentBatchPages.map(page => page.musicxmlFileId).filter(Boolean)
    const request = {
      musicxml_file_id: ids[0] || store.musicxmlFileId,
      musicxml_file_ids: ids.length ? ids : undefined,
      filename,
      target_key: settings.targetKey,
    }
    return format === 'mid'
      ? requireData(exportApi.exportMidi(request))
      : requireData(exportApi.exportMusicXml({ ...request, title }))
  }

  async function exportPages(format: 'png' | 'pdf', filename: string): Promise<void> {
    const ids = await renderExportSvgIds()
    if (format === 'pdf') {
      if (!ids.length) throw new ApiError({ key: 'convert.message.noPage' })
      const pdf = await requireData(exportApi.exportRenderedPdf(ids, filename))
      return saveFile(pdf.file_id, filename)
    }
    const page = ids[Math.min(finalRenderPageIndex.value, ids.length - 1)]
    if (!page) throw new ApiError({ key: 'convert.message.noExportPage' })
    const result = await requireData(exportApi.exportRenderedImages([page], filename, 300, 'png'))
    const file = result.files[0]
    if (!file) throw new ApiError({ key: 'convert.message.pngNoFile' })
    await saveFile(file.file_id, file.filename)
  }

  return { exportFormat, formatOptions, exportScore, exportMenuOpen, exportFormats }
}
