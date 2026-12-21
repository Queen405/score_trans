import { notice } from '../i18n/notice'
import { computed, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import type { JianpuSnapshotItem } from '../models/types'
import { parseJianpuPageSections } from '../utils/jianpuPageSections'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'

interface JianpuSnapshotsOptions {
  currentHistoryBatchId: () => number | null
  confirmDiscardUnsaved: (action: 'restore') => Promise<boolean>
  isViewingFinal: Ref<boolean>
  setFinalSvgFileIds: (ids: string[]) => void
}

/** 历史快照恢复以批次为单位，确认未保存编辑后再替换正文。 */
export function useJianpuSnapshots({ currentHistoryBatchId, confirmDiscardUnsaved, isViewingFinal, setFinalSvgFileIds }: JianpuSnapshotsOptions) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()

  const snapshotHistoryOpen = ref(false)
  const snapshotList = ref<JianpuSnapshotItem[]>([])
  const snapshotLoading = ref(false)
  const canOpenSnapshotHistory = computed(() => currentHistoryBatchId() !== null)

  async function loadJianpuSnapshots(): Promise<void> {
    const batchId = currentHistoryBatchId()
    if (!batchId) {
      snapshotList.value = []
      return
    }
    snapshotLoading.value = true
    try {
      const { data, error } = await historyApi.listJianpuSnapshots(batchId)
      if (error) {
        snapshotList.value = []
        message.error(error.message)
        return
      }
      snapshotList.value = data
    } finally {
      snapshotLoading.value = false
    }
  }

  function handleSnapshotHistoryShow(show: boolean): void {
    snapshotHistoryOpen.value = show
    if (show) void loadJianpuSnapshots()
  }

  function formatSnapshotTime(createdAt: string): string {
    return createdAt.slice(5, 16)
  }

  function snapshotSourceLabel(source: string): string {
    return t(snapshotSourceKey(source))
  }

  function snapshotSourceKey(source: string): string {
    if (source === 'reset') return 'convert.snapshot.sourceReset'
    if (source === 'auto') return 'convert.snapshot.sourceAuto'
    return 'convert.snapshot.sourceSave'
  }

  async function restoreJianpuSnapshot(snapshot: JianpuSnapshotItem): Promise<void> {
    if (!(await confirmDiscardUnsaved('restore'))) return
    const text = snapshot.jianpu_text
    const manualJianpu = store.currentPage?.manualJianpu === true
    isViewingFinal.value = false
    store.setBatchJianpuText(text, manualJianpu)
    const sections = parseJianpuPageSections(text)
    store.currentBatchPages.forEach((page, index) => {
      const section = sections.find((item) => item.pageIndex === index) ?? sections[index]
      if (!section) {
        store.patchPageById(page.id, {
          textAnchors: page.textAnchors.map((anchor) => ({ ...anchor, valid: false })),
        })
        return
      }
      const update = reconcileTextAnchors(
        page.textAnchorBaselineText,
        section.body,
        page.textAnchorBaselineAnchors,
        page.textAnchors,
      )
      store.patchPageById(page.id, {
        jianpuText: section.body,
        textAnchors: update.anchors,
      })
    })
    // 恢复的快照作为当前简谱的干净状态，不清除 OCR 或附件的未保存修改。
    if (!manualJianpu) store.markBatchJianpuClean()
    store.setBatchRenderPageFileIds([])
    setFinalSvgFileIds([])
    snapshotHistoryOpen.value = false
    const label = { key: snapshotSourceKey(snapshot.source) }
    const time = formatSnapshotTime(snapshot.created_at)
    log.addLog(notice('convert.snapshot.restoredLog', { label, time }))
    message.success(t('convert.snapshot.restored', { label, time }))
  }

  return {
    snapshotHistoryOpen, snapshotList, snapshotLoading, canOpenSnapshotHistory,
    handleSnapshotHistoryShow, formatSnapshotTime, snapshotSourceLabel,
    restoreJianpuSnapshot,
  }
}
