import { type LocalizedMessage } from '../i18n/notice'
import type { SourceTextAttachment, TextAnchor } from './types'
import type { BatchRevisionState } from '../utils/unsavedChangeState'
import type { JianpuLayoutConfig } from '../utils/jianpuLayout'

export type TaskPageStatus =
  | 'pending'
  | 'processing'
  | 'transcription_pending'
  | 'completed'
  | 'failed'
  | 'unrecognized'

export interface TaskPage {
  id: string
  batchId: string
  batchLabel: string
  batchSealed: boolean
  manualJianpu?: boolean
  historyPageId: number | null
  historyBatchId: number | null
  taskId: string
  inputFileName: string
  inputFileId: string
  sourceDocumentFileId: string
  sourceDocumentName: string
  sourcePageIndex: number
  sourceRotation: 0 | 90 | 180 | 270
  originalFileName: string
  originalFileId: string
  musicxmlFileId: string
  musicxmlText: string
  jianpuText: string
  ocrText: string
  jianpuDirty: boolean
  svgFileId: string
  svgFileIds: string[]
  overlayFileId: string
  sourceMapFileId: string
  textAnchors: TextAnchor[]
  textAnchorBaselineText: string
  textAnchorBaselineAnchors: TextAnchor[]
  textAttachments: SourceTextAttachment[]
  textHash: string
  status: TaskPageStatus
  taskProgressStatus?: string
  progressPercent: number
  progressMessage: LocalizedMessage | null
  errorMessage: LocalizedMessage[]
  omrFileId: string
  originalMusicxml: string
  workingMusicxml: string
  deletedSourceIds: string[]
  recognitionCandidateSelections: Record<string, string>
}

/** 页面身份由工作区分配。输入必须指明文件，其余字段由新建或恢复流程补齐。 */
export type TaskPageInput = Pick<TaskPage, 'inputFileName' | 'inputFileId'> & Partial<Omit<TaskPage, 'id'>>

/** 一个本地批次共用的编辑和排版状态，随最后一张源页一起释放。 */
export interface WorkspaceBatch {
  renderFileIds?: string[]
  ocrTexts?: Record<number, string>
  ocrDirty?: Record<number, boolean>
  renderStale?: boolean
  layoutKey?: string
  layoutOverride?: JianpuLayoutConfig | null
  text?: string
  textDirty?: boolean
  autoReviewPageIds?: string[]
  pendingPageIds?: string[]
  revisions?: BatchRevisionState
  unpersistable?: boolean
}

/** 来源页上的文字附件增量。未填的字段继续使用原值。 */
export interface TextAttachmentUpdate {
  sourcePageIndex: number
  sourceAttachmentId: string
  text?: string
  fontSize?: number
  offsetX?: number
  offsetY?: number
  deleted?: boolean
}
