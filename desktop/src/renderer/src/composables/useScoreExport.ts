import { ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { downloadBlob, exportApi } from '../api/export'
import { fetchFileBlob, requireData } from '../api/client'
import { isRenderAborted } from '../utils/renderAbort'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'

interface ScoreExportOptions {
  isRenderingFinal: Ref<boolean>
  flushPendingEdits: () => Promise<boolean>
  errorLine: Ref<number>
  jianpuText: Ref<string>
  renderExportSvgIds: () => Promise<string[]>
  finalRenderPageIndex: Ref<number>
  handleJianpuOutputBlocked: (action: 'export', error: unknown) => boolean
  extractErrorLineFromMessage: (msg: string) => number
}


/** 导出前提交未决编辑。图片与 PDF 等待出版校验，MusicXML 和 MIDI 使用同一份当前正文。 */
export function useScoreExport({
  isRenderingFinal, flushPendingEdits, errorLine, jianpuText, renderExportSvgIds,
  finalRenderPageIndex, handleJianpuOutputBlocked, extractErrorLineFromMessage,
}: ScoreExportOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()

  const exportFormat = ref('pdf')
  const formatOptions = [
    { label: 'PDF', value: 'pdf' },
    { label: 'PNG', value: 'png' },
    { label: 'MIDI', value: 'mid' },
    { label: 'MusicXML', value: 'musicxml' },
  ]

  async function exportScore(): Promise<void> {
    if (store.isBusy || isRenderingFinal.value || !(await flushPendingEdits())) return
    store.setBusy(true)
    errorLine.value = -1
    try {
      const format = exportFormat.value
      if (format === 'mid') {
        const filename = getExportFilename('mid')
        const batchText = jianpuText.value
        const musicxmlFileIds = store.currentBatchPages.map((page) => page.musicxmlFileId).filter(Boolean)
        const result = batchText.trim()
          ? await requireData(exportApi.exportMidiText({ jianpu_text: batchText, filename, title: t('convert.exportTitle') }))
          : await requireData(exportApi.exportMidi({
            musicxml_file_id: musicxmlFileIds[0] || store.musicxmlFileId,
            musicxml_file_ids: musicxmlFileIds.length ? musicxmlFileIds : undefined,
            filename,
            target_key: settings.targetKey,
          }))
        await finalizeExport({ fileId: result.file_id }, filename)
        log.addLog(t('convert.message.exportDoneLog', { filename }))
        message.success(t('convert.message.exportDone'))
        return
      }
      if (format === 'musicxml') {
        const filename = getExportFilename('musicxml')
        const batchText = jianpuText.value
        const musicxmlFileIds = store.currentBatchPages.map((page) => page.musicxmlFileId).filter(Boolean)
        const result = batchText.trim()
          ? await requireData(exportApi.exportMusicXmlText({ jianpu_text: batchText, filename, title: t('convert.exportTitle') }))
          : await requireData(exportApi.exportMusicXml({
              musicxml_file_id: musicxmlFileIds[0] || store.musicxmlFileId,
              musicxml_file_ids: musicxmlFileIds.length ? musicxmlFileIds : undefined,
              filename,
              title: t('convert.exportTitle'),
              target_key: settings.targetKey,
            }))
        await finalizeExport({ fileId: result.file_id }, filename)
        log.addLog(t('convert.message.exportDoneLog', { filename }))
        message.success(t('convert.message.exportDone'))
        return
      }
      if (format === 'png') {
        const ids = await renderExportSvgIds()
        const svgFileId = ids[Math.min(finalRenderPageIndex.value, ids.length - 1)]
        if (!svgFileId) throw new Error(t('convert.message.noExportPage'))
        const filename = getExportFilename('png')
        const result = await requireData(
          exportApi.exportRenderedImages([svgFileId], filename, 300, 'png'),
        )
        const exported = result.files[0]
        if (!exported) throw new Error(t('convert.message.pngNoFile'))
        await finalizeExport({ fileId: exported.file_id }, exported.filename)
        log.addLog(t('convert.message.exportDoneLog', { filename }))
        message.success(t('convert.message.exportDone'))
        return
      }

      const svgIds = await renderExportSvgIds()
      if (!svgIds.length) throw new Error(t('convert.message.noPage'))
      const filename = getExportFilename('pdf')
      const result = await requireData(exportApi.exportRenderedPdf(svgIds, filename))
      await finalizeExport({ fileId: result.file_id }, filename)
      log.addLog(t('convert.message.exportDoneLog', { filename }))
      message.success(t('convert.message.exportDone'))
    } catch (e: unknown) {
      if (isRenderAborted(e)) return
      const raw = e instanceof Error ? e.message : String(e)
      if (handleJianpuOutputBlocked('export', e)) return
      errorLine.value = extractErrorLineFromMessage(raw)
      log.addError(t('convert.message.exportFailed', { msg: raw }))
      message.error(raw)
    } finally {
      store.setBusy(false)
    }
  }

  async function downloadFile(fileId: string, filename: string): Promise<void> {
    const result = await fetchFileBlob(fileId)
    if (result.error) throw result.error
    downloadBlob(result.data, filename)
  }

  function getExportFilename(format: string): string {
    const base = store.currentBatchLabel
    switch (format) {
      case 'mid':
        return `${base}.mid`
      case 'musicxml':
        return `${base}.musicxml`
      case 'png':
        return `${base}.png`
      case 'pdf':
        return `${base}.pdf`
      default:
        return base
    }
  }

  type ExportSource =
    | { fileId: string }
    | { buffer: ArrayBuffer }

  async function finalizeExport(source: ExportSource, filename: string): Promise<void> {
    const dir = settings.outputDir?.trim()
    const api = window.api
    if (!dir || !api.saveExportFile) {
      if ('fileId' in source) {
        await downloadFile(source.fileId, filename)
      } else {
        downloadBlob(new Blob([source.buffer]), filename)
      }
      return
    }

    let ipcSource: { buffer: ArrayBuffer }
    if ('fileId' in source) {
      const result = await fetchFileBlob(source.fileId)
      if (result.error) throw result.error
      ipcSource = { buffer: await result.data.arrayBuffer() }
    } else {
      ipcSource = source
    }

    const savedPath = await api.saveExportFile(ipcSource, dir, filename)
    message.success(t('convert.message.savedTo', { path: savedPath }))
    if (api.openFolder) {
      await api.openFolder(dir)
    }
  }

  return { exportFormat, formatOptions, exportScore }
}
