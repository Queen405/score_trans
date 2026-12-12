import { ref } from 'vue'

/** 用比例记录左右栏和即时预览区尺寸，拖动与键盘调整共用范围。 */
export function useWorkspacePanes() {
  const WORKSPACE_PANE_MIN = 40
  const WORKSPACE_PANE_MAX = 100 - WORKSPACE_PANE_MIN
  const WORKSPACE_CENTER_RATIO = 50
  const WORKSPACE_CENTER_SNAP_PX = 20
  const WORKSPACE_CENTER_GUIDE_PX = 40
  const WORKSPACE_RATIO_KEY = 'score-trans.workspace-left-ratio'
  const savedWorkspaceRatio = Number(localStorage.getItem(WORKSPACE_RATIO_KEY) ?? WORKSPACE_CENTER_RATIO)
  const workspaceLeftRatio = ref(
    Number.isFinite(savedWorkspaceRatio) ? clampWorkspaceRatio(savedWorkspaceRatio) : WORKSPACE_CENTER_RATIO,
  )
  const workspaceResize = ref<{ pointerId: number; grabOffset: number; showCenterGuide: boolean } | null>(null)
  const liveEditorRatio = ref(Number(localStorage.getItem("score-trans.live-editor-ratio") || 50))
  let liveResizeStart: { y: number; ratio: number; height: number } | null = null

  function clampWorkspaceRatio(ratio: number): number {
    return Math.max(WORKSPACE_PANE_MIN, Math.min(WORKSPACE_PANE_MAX, ratio))
  }

  function startWorkspaceResize(event: PointerEvent): void {
    if (event.button !== 0 || workspaceResize.value) return
    event.preventDefault()
    const divider = event.currentTarget as HTMLElement
    const { left, width } = divider.getBoundingClientRect()
    divider.setPointerCapture(event.pointerId)
    workspaceResize.value = {
      pointerId: event.pointerId,
      grabOffset: event.clientX - left - width / 2,
      showCenterGuide: false,
    }
  }

  function moveWorkspaceResize(event: PointerEvent): void {
    const drag = workspaceResize.value
    if (drag?.pointerId !== event.pointerId) return
    const layout = (event.currentTarget as HTMLElement).parentElement!
    const { left, width } = layout.getBoundingClientRect()
    const position = event.clientX - left - drag.grabOffset
    const center = width * WORKSPACE_CENTER_RATIO / 100
    const distanceFromCenter = Math.abs(position - center)
    drag.showCenterGuide = distanceFromCenter <= WORKSPACE_CENTER_GUIDE_PX
    workspaceLeftRatio.value = distanceFromCenter <= WORKSPACE_CENTER_SNAP_PX
      ? WORKSPACE_CENTER_RATIO
      : clampWorkspaceRatio(position / width * 100)
  }

  function finishWorkspaceResize(event: PointerEvent): void {
    if (workspaceResize.value?.pointerId !== event.pointerId) return
    workspaceResize.value = null
    localStorage.setItem(WORKSPACE_RATIO_KEY, String(workspaceLeftRatio.value))
  }

  function resizeWorkspaceWithKeyboard(event: KeyboardEvent): void {
    const step = 5
    let ratio: number
    switch (event.key) {
      case 'ArrowLeft': ratio = workspaceLeftRatio.value - step; break
      case 'ArrowRight': ratio = workspaceLeftRatio.value + step; break
      case 'Home': ratio = WORKSPACE_PANE_MIN; break
      case 'End': ratio = WORKSPACE_PANE_MAX; break
      default: return
    }
    event.preventDefault()
    workspaceLeftRatio.value = clampWorkspaceRatio(ratio)
    localStorage.setItem(WORKSPACE_RATIO_KEY, String(workspaceLeftRatio.value))
  }

  function startLiveResize(event: MouseEvent): void {
    event.preventDefault()
    const target = event.currentTarget as HTMLElement
    const parent = target.parentElement
    if (!parent) return
    liveResizeStart = { y: event.clientY, ratio: liveEditorRatio.value, height: parent.clientHeight }
    document.body.classList.add("live-resizing")
    const move = (e: MouseEvent) => { if (!liveResizeStart) return; const next = liveResizeStart.ratio + ((e.clientY-liveResizeStart.y)/liveResizeStart.height)*100; liveEditorRatio.value = Math.max(20, Math.min(80, next)) }
    const up = () => { localStorage.setItem("score-trans.live-editor-ratio", String(liveEditorRatio.value)); liveResizeStart=null; document.body.classList.remove("live-resizing"); window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up) }
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up)
  }

  return {
    WORKSPACE_PANE_MIN, WORKSPACE_PANE_MAX, WORKSPACE_CENTER_RATIO, workspaceLeftRatio,
    workspaceResize, liveEditorRatio, startWorkspaceResize, moveWorkspaceResize,
    finishWorkspaceResize, resizeWorkspaceWithKeyboard, startLiveResize,
  }
}
