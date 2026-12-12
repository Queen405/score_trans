import { computed, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { t } from '../i18n'

interface DiscardConfirmationOptions {
  hasPendingMeasureEdit: () => boolean
}


/** 一次只保留一个待确认的替换请求，后来的操作先结束上一次等待。 */
export function useDiscardConfirmation({ hasPendingMeasureEdit }: DiscardConfirmationOptions) {
  const store = useWorkspaceStore()

  const discardConfirmVisible = ref(false)
  type DiscardAction = 'reset' | 'restore' | 'newJianpu'
  const discardConfirmAction = ref<DiscardAction>('reset')
  let discardConfirmResolver: ((value: boolean) => void) | null = null
  const discardActionLabel = computed(() =>
    discardConfirmAction.value === 'reset'
      ? t('convert.discard.actionReset')
      : t('convert.discard.actionRestore'),
  )

  function confirmDiscardUnsaved(action: DiscardAction): Promise<boolean> {
    if (!store.currentBatchHasUnsavedChanges && !(action === 'newJianpu' && hasPendingMeasureEdit())) {
      return Promise.resolve(true)
    }
    settleDiscardConfirmation(false)
    discardConfirmAction.value = action
    discardConfirmVisible.value = true
    return new Promise((resolve) => {
      discardConfirmResolver = resolve
    })
  }

  function settleDiscardConfirmation(value: boolean): void {
    const resolve = discardConfirmResolver
    discardConfirmResolver = null
    discardConfirmVisible.value = false
    resolve?.(value)
  }

  return {
    discardConfirmVisible, discardConfirmAction, discardActionLabel,
    confirmDiscardUnsaved, settleDiscardConfirmation,
  }
}
