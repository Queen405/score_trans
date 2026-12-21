import type { LocalizedMessage } from '../../i18n/notice'
import type { HistoryBatch, HistoryPage } from '../../models/types'
import type { TaskPage } from '../../models/workspace'
import type { useLogStore } from '../../stores/log'
import type { useSettingsStore } from '../../stores/settings'
import type { useWorkspaceStore } from '../../stores/workspace'
import type { ReadyMusicXmlPage } from '../../utils/musicXmlBatch'
import type { RecognitionTarget } from '../../utils/recognitionResults'

export interface BatchTranscriptionOptions {
  isClosed: () => boolean
  markPageProcessing: (target: RecognitionTarget, message: LocalizedMessage, percent: number, status?: string) => void
  batchPagesForPage: (pageId: string) => TaskPage[]
  syncStoreFromHistoryPage: (pageId: string, page: HistoryPage) => void
  clearOwnedLiveRecognitionPage: (pageId: string) => void
  recognitionControl: <T>(action: () => Promise<T>) => Promise<T>
  maybeRenderCompletedBatchForPage: (pageId: string, savedBatch?: HistoryBatch) => Promise<void>
}

export interface TranscriptionContext extends BatchTranscriptionOptions {
  store: ReturnType<typeof useWorkspaceStore>
  log: ReturnType<typeof useLogStore>
  settings: ReturnType<typeof useSettingsStore>
  warnPreview: (warning: LocalizedMessage) => void
  readyOmrPages: Map<string, ReadyMusicXmlPage>
}
