import { historyApi } from '../../api/history'
import type { ApiResult } from '../../api/client'
import type { HistoryPage, HistoryPageUpdateRequest } from '../../models/types'
import { createKeyedAsyncQueue } from '../../utils/asyncCoordination'

// 上传、轮转与识别结果共用同一页的写入顺序。不同页可以独立完成。
const queue = createKeyedAsyncQueue<number>()

export function saveRecognitionPage(id: number, patch: HistoryPageUpdateRequest): Promise<ApiResult<HistoryPage>> {
  return queue.enqueue(id, () => historyApi.updatePage(id, patch))
}
