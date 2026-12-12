import { errorNotice, type LocalizedMessage } from '../i18n/notice'
import { ref } from 'vue'
import { requireData } from '../api/client'
import { filesApi } from '../api/files'
import type { UploadResponse } from '../models/types'

// 字节发送完仍须等待后端处理 PDF 或图像，收到有效结果后才显示 100%。
const TRANSFER_PERCENT = 85

export function useFileUpload() {
  const uploading = ref(false)
  const progress = ref(0)
  const phase = ref<'upload' | 'processing'>('upload')
  const error = ref<LocalizedMessage | null>(null)

  async function upload(file: File): Promise<UploadResponse | null> {
    uploading.value = true
    error.value = null
    progress.value = 0
    phase.value = 'upload'
    try {
      const result = await requireData(filesApi.upload(file, {
        onBytes(loaded, total) {
          progress.value = Math.min(TRANSFER_PERCENT, Math.round(loaded / total * TRANSFER_PERCENT))
        },
        onTransferred() {
          phase.value = 'processing'
          progress.value = TRANSFER_PERCENT
        },
      }))
      progress.value = 100
      return result
    } catch (e: unknown) {
      error.value = errorNotice(e)
      return null
    } finally {
      uploading.value = false
    }
  }

  return { uploading, progress, phase, error, upload }
}
