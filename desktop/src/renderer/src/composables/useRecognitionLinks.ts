import { onUnmounted, ref, watch } from 'vue'

/** 识别页的外部链接和群名片。关闭时解除文档点击监听。 */
export function useRecognitionLinks() {
  const WEBSITE_URL = 'https://www.score-trans.com'
  function openWebsite(): void {
    void window.api.openExternal(WEBSITE_URL)
  }

  const GITHUB_URL = 'https://github.com/Queen405/score_trans'
  function openGithub(): void {
    void window.api.openExternal(GITHUB_URL)
  }

  const qqOpen = ref(false)
  const qqWrapRef = ref<HTMLElement | null>(null)
  function toggleQq(): void {
    qqOpen.value = !qqOpen.value
  }
  function onQqDocClick(e: MouseEvent): void {
    const el = qqWrapRef.value
    if (!qqOpen.value || !el) return
    if (!e.composedPath().includes(el)) qqOpen.value = false
  }
  watch(qqOpen, (open) => {
    if (open) document.addEventListener('click', onQqDocClick)
    else document.removeEventListener('click', onQqDocClick)
  })
  onUnmounted(() => document.removeEventListener('click', onQqDocClick))

  return { openWebsite, openGithub, qqOpen, qqWrapRef, toggleQq }
}
