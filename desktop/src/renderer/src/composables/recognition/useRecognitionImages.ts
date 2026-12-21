import { notice, errorNotice } from '../../i18n/notice'
import { ref } from 'vue'
import { useWorkspaceStore } from '../../stores/workspace'
import { useLogStore } from '../../stores/log'
import { saveRecognitionPage } from './pageWrites'
import { filesApi, type ImageRotationDirection } from '../../api/files'
import { requireData } from '../../api/client'
import type { TaskPage } from '../../models/workspace'
import { notifyHistoryUpdated } from '../../utils/historyEvents'
import { useFileUpload } from '../useFileUpload'
import { uploadedInputPages } from '../../utils/uploadedInput'
import type { UploadedInputPage } from '../../models/types'
import { useMessage } from 'naive-ui'
import { t } from '../../i18n'
import { isPreviewable } from '../../utils/recognitionResults'

/** 按页面跟踪旋转与重新上传，防止同一页重复提交。 */
export function useRecognitionImages() {
  const store = useWorkspaceStore()
  const log = useLogStore()
  const message = useMessage()

  const rotatingPageIds = ref<Set<string>>(new Set())
  const reupload = useFileUpload()

  function isRotatableImage(fileName: string): boolean {
    return /\.(png|jpe?g|tiff?|webp|bmp)$/i.test(fileName)
  }

  function canRotateImage(page: TaskPage): boolean {
    return !!page.inputFileId && isRotatableImage(page.inputFileName)
  }

  function isRotatingPage(pageId: string): boolean {
    return rotatingPageIds.value.has(pageId)
  }

  async function rotatePageImage(page: TaskPage, direction: ImageRotationDirection): Promise<void> {
    if (page.status === 'processing' || isRotatingPage(page.id)) return
    const fileId = page.originalFileId || page.inputFileId
    if (!fileId) return
    const updateOriginal = !!page.originalFileId
    rotatingPageIds.value = new Set(rotatingPageIds.value).add(page.id)
    try {
      const result = await requireData(filesApi.rotate(fileId, direction))
      const patch: Partial<TaskPage> = {
        inputFileId: result.file_id,
        inputFileName: result.filename,
      }
      if (page.sourceDocumentFileId) {
        const delta = direction === 'left' ? 270 : 90
        patch.sourceRotation = ((page.sourceRotation + delta) % 360) as 0 | 90 | 180 | 270
      }
      if (updateOriginal) {
        patch.originalFileId = result.file_id
        patch.originalFileName = result.filename
      }
      if (page.historyPageId) {
        await requireData(saveRecognitionPage(page.historyPageId, {
          input_file_id: result.file_id,
          input_file_name: result.filename,
          source_rotation: patch.sourceRotation ?? page.sourceRotation,
        }))
      }
      store.patchPageById(page.id, patch)
      if (page.historyPageId) notifyHistoryUpdated()
      const label = { key: direction === 'left'
        ? 'recognize.uploads.rotateLeft'
        : 'recognize.uploads.rotateRight' }
      log.addLog(notice('recognize.log.rotated', { name: result.filename, direction: label }))
    } catch (error: unknown) {
      message.error(t('recognize.message.rotateFailed', { detail: errorNotice(error) }))
    } finally {
      const next = new Set(rotatingPageIds.value)
      next.delete(page.id)
      rotatingPageIds.value = next
    }
  }

  async function onFileUploaded(input: UploadedInputPage): Promise<void> {
    store.addInputPage(input.inputFileName, input.inputFileId, input)
    log.addLog(notice('recognize.log.added', { name: input.inputFileName }))
  }

  function reuploadForPage(page: TaskPage): void {
    if (reupload.uploading.value) return
    const input = document.createElement('input')
    input.type = 'file'
    input.accept = '.pdf,.png,.jpg,.jpeg,.tif,.tiff,.musicxml,.xml,.mxl,.txt'
    input.onchange = async () => {
      const file = input.files?.[0]
      if (!file) return
      log.addLog(notice('recognize.log.reuploading', { name: file.name }))
      const result = await reupload.upload(file)
      if (result) {
        const input = uploadedInputPages(result)[0]
        if (!input) return
        const { inputFileId, inputFileName } = input
        const previewable = isPreviewable(inputFileName)
        store.patchPageById(page.id, {
          inputFileId,
          inputFileName,
          sourceDocumentFileId: input.sourceDocumentFileId,
          sourceDocumentName: input.sourceDocumentName,
          sourcePageIndex: input.sourcePageIndex,
          sourceRotation: input.sourceRotation,
          originalFileId: previewable ? inputFileId : '',
          originalFileName: previewable ? inputFileName : '',
          musicxmlFileId: '',
          musicxmlText: '',
          jianpuText: '',
          ocrText: '',
          svgFileId: '',
          status: 'pending',
          errorMessage: [],
        })
        log.addLog(notice('recognize.log.reuploadSuccess', { name: inputFileName }))
      } else {
        message.error(t('recognize.message.reuploadFailed'))
      }
    }
    input.click()
  }

  return {
    canRotateImage, isRotatingPage, rotatePageImage, onFileUploaded,
    reuploadForPage,
  }
}
