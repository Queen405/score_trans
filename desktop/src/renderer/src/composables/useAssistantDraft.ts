import { computed, ref } from 'vue'
import { t } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'
import { assistantIssue } from '../utils/assistantIssue'
import { parseJianpuPageSections } from '../utils/jianpuPageSections'

function selectedPageNumber(score: string, index: number, count: number): number | undefined {
  if (!score.trim()) return undefined
  const sections = parseJianpuPageSections(score)
  if (index >= 0 && sections[0].markerLine) {
    if (!sections[index] || sections.some((section, order) => section.pageIndex !== order)) {
      throw new Error(t('components.aiAssistant.attachPageUnavailable'))
    }
    return index + 1
  }
  if (count > 1) throw new Error(t('components.aiAssistant.attachPageUnavailable'))
  return undefined
}

function attachmentLabel(index: number, total: number, name?: string): string {
  const base = t('components.aiAssistant.attachCurrentJianpu')
  if (index >= 0 && total > 1) {
    const key = name ? 'attachPageWithName' : 'attachWithPage'
    return base + t(`components.aiAssistant.${key}`, { current: index + 1, total, name: name ?? '' })
  }
  return name ? base + t('components.aiAssistant.attachWithName', { name }) : base
}

export function useAssistantDraft() {
  const task = useWorkspaceStore()
  const draft = ref('')
  const includeCurrentJianpu = ref(true)
  const index = computed(() => task.currentPage ? task.currentBatchPages.indexOf(task.currentPage) : -1)
  const includeJianpuLabel = computed(() =>
    attachmentLabel(index.value, task.currentBatchPages.length, task.currentPage?.inputFileName),
  )
  const issueQuestion = computed(() => {
    const hint = assistantIssue(task.currentPage)
    return hint && index.value >= 0
      ? t('components.aiAssistant.issueQuestion', { n: index.value + 1, reason: t(hint.key, hint.params) })
      : ''
  })

  function fillHelp(question: string): void {
    if (!question || draft.value.trim()) return
    // 仅填写可检查的草稿，发送仍由用户确认。失败页可以没有简谱正文。
    includeCurrentJianpu.value = false
    draft.value = question
  }

  function attachment(): { score?: string; pageNumber?: number } {
    if (!includeCurrentJianpu.value) return {}
    const score = task.currentBatchJianpuText
    return { score, pageNumber: selectedPageNumber(score, index.value, task.currentBatchPages.length) }
  }

  return { draft, includeCurrentJianpu, includeJianpuLabel, issueQuestion, fillHelp, attachment }
}
