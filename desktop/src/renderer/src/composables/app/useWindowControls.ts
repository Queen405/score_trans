import { onMounted, onUnmounted, ref } from 'vue'

/** 跟踪当前窗口的最大化状态，销毁时解除主进程监听。 */
export function useWindowControls() {
  const isMaximized = ref(false)
  let removeMaximizedListener: (() => void) | null = null

  function minimizeWindow(): void {
    void window.api.minimizeWindow()
  }

  function toggleMaximizeWindow(): void {
    void window.api.toggleMaximizeWindow().then((value) => {
      isMaximized.value = value
    })
  }

  function closeWindow(): void {
    void window.api.closeWindow()
  }

  onMounted(() => {
    window.api
      .isMaximized()
      .then((value) => {
        isMaximized.value = value
      })
      .catch(() => {
        isMaximized.value = false
      })
    removeMaximizedListener = window.api.onMaximizedChanged((value) => {
      isMaximized.value = value
    })
  })
  onUnmounted(() => {
    removeMaximizedListener?.()
  })

  return { isMaximized, minimizeWindow, toggleMaximizeWindow, closeWindow }
}
