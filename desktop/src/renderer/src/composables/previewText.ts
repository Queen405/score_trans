import { fetchFileBlob, requireData } from '../api/client'
import { createFileTextCache } from '../utils/fileTextCache'

// 多个预览共享文件请求，调用方的取消信号只结束自己的等待。
export const fetchCachedFileText = createFileTextCache(async fileId => {
  const blob = await requireData(fetchFileBlob(fileId))
  return blob.text()
})
