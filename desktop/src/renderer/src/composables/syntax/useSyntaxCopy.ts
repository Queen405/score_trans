import { onBeforeUnmount, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { t } from '../../i18n'

/** 复制例谱后短暂显示完成状态，页面销毁时清除计时器。 */
export function useSyntaxCopy() {
  const message = useMessage()
  const copiedBlock = ref<string | null>(null)
  let copyResetTimer: ReturnType<typeof setTimeout> | null = null

  let generation = 0

  async function copyExample(block: string, content: string): Promise<void> {
    const request = ++generation
    try {
      await window.navigator.clipboard.writeText(content)
      if (request !== generation) return
      copiedBlock.value = block
      message.success(t('syntax.message.exampleCopied'))
      if (copyResetTimer) clearTimeout(copyResetTimer)
      copyResetTimer = setTimeout(() => {
        copiedBlock.value = null
      }, 1600)
    } catch {
      if (request !== generation) return
      message.error(t('syntax.message.copyFailed'))
    }
  }

  onBeforeUnmount(() => {
    generation++
    if (copyResetTimer) clearTimeout(copyResetTimer)
  })

  return { copiedBlock, copyExample }
}
