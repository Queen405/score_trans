import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import { useAssistantStore } from '../stores/assistant'
import type { Ref } from 'vue'

interface AssistantWindowOptions {
  openThinkKeys: Ref<Set<number>>
  autoScrollEnabled: Ref<boolean>
  scrollToBottom: () => void
  props: Readonly<{ workspaceActive: boolean }>
}


/** 助手浮窗的拖动、停靠与展开动画。一个实例独占指针状态和动画计时器。 */
export function useAssistantWindow({ openThinkKeys, autoScrollEnabled, scrollToBottom, props }: AssistantWindowOptions) {
  const assistant = useAssistantStore()

  const open = computed(() => animPhase.value === 'open' || animPhase.value === 'opening')
  const isFabDragging = ref(false)
  const isPanelDragging = ref(false)
  const panelWasDragged = ref(false)
  const fabLeft = ref(0)
  const fabTop = ref(0)
  const panelLeft = ref(24)
  const panelTop = ref(48)
  const panelHead = ref<HTMLElement | null>(null)
  const fabStyle = computed(() => ({
    left: `${fabLeft.value}px`,
    top: `${fabTop.value}px`,
  }))
  const panelStyle = computed((): CSSProperties => ({
    left: `${panelLeft.value}px`,
    top: `${panelTop.value}px`,
    width: `${panelSize.value.width}px`,
    height: `${panelSize.value.height}px`,
  }))

  // Transition state — single source of truth
  type AnimPhase = 'idle' | 'opening' | 'open' | 'closing'
  const ANIM_MS = 280
  const animPhase = ref<AnimPhase>('idle')
  const showPanel = ref(false)
  const animOrigin = ref({ x: 0, y: 0 })
  let animationTimer: ReturnType<typeof setTimeout> | null = null

  /** FAB is visible when not in the 'open' phase (i.e. idle, opening, closing). */
  const showFab = computed(() => animPhase.value !== 'open')

  /** Panel is mounted during 'opening', 'open', 'closing'. */
  watch(animPhase, (phase) => {
    if (phase === 'opening' || phase === 'closing') {
      showPanel.value = true
    }
  })

  /** Compute transform-origin for the panel based on the FAB's current position. */
  const panelAnimStyle = computed((): CSSProperties => {
    const base = { ...panelStyle.value }
    if (animPhase.value === 'opening' || animPhase.value === 'closing') {
      base.transformOrigin = `${animOrigin.value.x}px ${animOrigin.value.y}px`
    }
    return base
  })

  function animationClass(target: 'fab' | 'panel'): string {
    switch (animPhase.value) {
      case 'opening': return target === 'fab' ? 'anim-fab-exit' : 'anim-panel-enter'
      case 'closing': return target === 'fab' ? 'anim-fab-enter' : 'anim-panel-exit'
      default: return ''
    }
  }

  function finishAnim(phase: AnimPhase): void {
    if (animPhase.value !== phase) return // user clicked during animation
    if (phase === 'opening') {
      animPhase.value = 'open'
    } else {
      showPanel.value = false
      animPhase.value = 'idle'
    }
  }

  function scheduleAnimationFinish(phase: AnimPhase): void {
    if (animationTimer !== null) clearTimeout(animationTimer)
    animationTimer = setTimeout(() => {
      animationTimer = null
      finishAnim(phase)
    }, ANIM_MS)
  }

  function openPanel(): void {
    openThinkKeys.value.clear()
    panelWasDragged.value = false
    positionPanelNearFab()
    animOrigin.value = {
      x: fabLeft.value + FAB_SIZE / 2 - panelLeft.value,
      y: fabTop.value + FAB_SIZE / 2 - panelTop.value,
    }
    animPhase.value = 'opening'
    autoScrollEnabled.value = true
    if (!assistant.sessions.length) assistant.loadSessions()
    nextTick(scrollToBottom)
    scheduleAnimationFinish('opening')
  }

  function closePanel(): void {
    if (panelWasDragged.value) {
      anchorFabToPanel()
    }
    animOrigin.value = {
      x: fabLeft.value + FAB_SIZE / 2 - panelLeft.value,
      y: fabTop.value + FAB_SIZE / 2 - panelTop.value,
    }
    animPhase.value = 'closing'
    scheduleAnimationFinish('closing')
  }

  /** When closing the panel, move the FAB to the panel's current location so the bubble follows. */
  function anchorFabToPanel(): void {
    const size = panelSize.value
    const preferLeftSide = panelLeft.value + size.width / 2 < (SIDEBAR_WIDTH + window.innerWidth) / 2
    const nextLeft = preferLeftSide
      ? panelLeft.value
      : panelLeft.value + size.width - FAB_SIZE
    const nextTop = panelTop.value + size.height / 2 - FAB_SIZE / 2
    fabLeft.value = clamp(nextLeft, fabBoundsLeft(), fabBoundsRight())
    fabTop.value = clamp(nextTop, fabBoundsTop(), fabBoundsBottom())
    settleFabPosition()
  }

  const FAB_SIZE = 46
  const FAB_MARGIN = 10
  const FAB_SNAP_DISTANCE = 104
  const FAB_POSITION_KEY = 'score-trans-ai-assistant-fab'
  const PANEL_GAP = 10
  const FAB_DOCK_REVEAL = FAB_SIZE / 2 // pixels visible when half-docked

  /** Layout boundaries — FAB must stay inside the main content area (right of sidebar, below titlebar). */
  const SIDEBAR_WIDTH = 52
  const TITLEBAR_HEIGHT = 38
  const panelSize = ref(getPanelSize())

  /** Fully inside left boundary. */
  function fabBoundsLeft(): number {
    return SIDEBAR_WIDTH + FAB_MARGIN
  }
  /** Fully inside right boundary. */
  function fabBoundsRight(): number {
    return window.innerWidth - FAB_SIZE - FAB_MARGIN
  }
  /** Fully inside top boundary. */
  function fabBoundsTop(): number {
    return TITLEBAR_HEIGHT + FAB_MARGIN
  }
  /** Fully inside bottom boundary. */
  function fabBoundsBottom(): number {
    return window.innerHeight - FAB_SIZE - FAB_MARGIN
  }

  /** Half-docked left (FAB peeks from left edge of main content). */
  function dockLeft(): number {
    return SIDEBAR_WIDTH + FAB_DOCK_REVEAL - FAB_SIZE
  }
  /** Half-docked right. */
  function dockRight(): number {
    return window.innerWidth - FAB_DOCK_REVEAL
  }

  let fabDrag:
    | {
        pointerId: number
        startX: number
        startY: number
        startLeft: number
        startTop: number
        moved: boolean
      }
    | null = null

  let panelDrag:
    | {
        pointerId: number
        startX: number
        startY: number
        startLeft: number
        startTop: number
      }
    | null = null

  onMounted(() => {
    initFabPosition()
    window.addEventListener('resize', handleWindowResize)
    assistant.loadSessions()
  })

  onUnmounted(() => {
    assistant.abortStream()
    if (animationTimer !== null) {
      clearTimeout(animationTimer)
      animationTimer = null
    }
    window.removeEventListener('resize', handleWindowResize)
  })

  watch(() => props.workspaceActive, (active) => {
    if (!active) openThinkKeys.value.clear()
  })

  watch(() => assistant.currentSessionId, (sessionId, previousId) => {
    // The first response can assign a real ID to the conversation we are already viewing.
    if (!previousId && assistant.sending && sessionId === assistant.streamSessionId) return
    openThinkKeys.value.clear()
  })

  watch(
    () => [assistant.messages.map((item) => `${item.id}:${item.content.length}`).join('|'), assistant.sending, open.value],
    () => {
      if (!open.value || !autoScrollEnabled.value) return
      nextTick(scrollToBottom)
    },
  )

  function handleFabPointerDown(event: PointerEvent): void {
    if (event.button !== 0) return
    const target = event.currentTarget as HTMLElement
    target.setPointerCapture(event.pointerId)
    isFabDragging.value = true
    fabDrag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startLeft: fabLeft.value,
      startTop: fabTop.value,
      moved: false,
    }
  }

  function handleFabPointerMove(event: PointerEvent): void {
    if (!fabDrag || fabDrag.pointerId !== event.pointerId) return
    const dx = event.clientX - fabDrag.startX
    const dy = event.clientY - fabDrag.startY
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) fabDrag.moved = true
    fabLeft.value = clamp(fabDrag.startLeft + dx, dockLeft(), dockRight())
    fabTop.value = clamp(fabDrag.startTop + dy, fabBoundsTop(), fabBoundsBottom())
  }

  function handleFabPointerUp(event: PointerEvent): void {
    if (!fabDrag || fabDrag.pointerId !== event.pointerId) return
    const moved = fabDrag.moved
    endFabDrag(event)
    if (moved) {
      settleFabPosition()
    } else {
      openPanel()
    }
  }

  function handleFabPointerCancel(event: PointerEvent): void {
    endFabDrag(event)
    settleFabPosition()
  }

  function endFabDrag(event: PointerEvent): void {
    const target = event.currentTarget as HTMLElement
    if (target.hasPointerCapture(event.pointerId)) target.releasePointerCapture(event.pointerId)
    isFabDragging.value = false
    fabDrag = null
  }

  function handlePanelPointerDown(event: PointerEvent): void {
    if (event.button !== 0) return
    const target = event.target as HTMLElement | null
    if (target?.closest('button, label, input, a')) return
    panelHead.value?.setPointerCapture(event.pointerId)
    isPanelDragging.value = true
    panelDrag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startLeft: panelLeft.value,
      startTop: panelTop.value,
    }
  }

  function handlePanelPointerMove(event: PointerEvent): void {
    if (!panelDrag || panelDrag.pointerId !== event.pointerId) return
    const dx = event.clientX - panelDrag.startX
    const dy = event.clientY - panelDrag.startY
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) panelWasDragged.value = true
    const size = panelSize.value
    panelLeft.value = clamp(
      panelDrag.startLeft + dx,
      SIDEBAR_WIDTH + PANEL_GAP,
      window.innerWidth - size.width - PANEL_GAP,
    )
    panelTop.value = clamp(
      panelDrag.startTop + dy,
      TITLEBAR_HEIGHT + PANEL_GAP,
      window.innerHeight - size.height - PANEL_GAP,
    )
  }

  function handlePanelPointerUp(event: PointerEvent): void {
    if (!panelDrag || panelDrag.pointerId !== event.pointerId) return
    endPanelDrag(event)
  }

  function handlePanelPointerCancel(event: PointerEvent): void {
    endPanelDrag(event)
  }

  function endPanelDrag(event: PointerEvent): void {
    if (panelHead.value?.hasPointerCapture(event.pointerId)) {
      panelHead.value.releasePointerCapture(event.pointerId)
    }
    isPanelDragging.value = false
    panelDrag = null
  }

  function initFabPosition(): void {
    const saved = localStorage.getItem(FAB_POSITION_KEY)
    if (saved) {
      try {
        const parsed = JSON.parse(saved) as {
          relX?: number; relY?: number
          dock?: 'left' | 'right' | null
        }
        // Restore half-dock state if saved
        if (parsed.dock === 'left') {
          fabLeft.value = dockLeft()
          fabTop.value = clamp(
            parsed.relY !== undefined ? fromRelative(0, parsed.relY).top : fabBoundsTop(),
            fabBoundsTop(), fabBoundsBottom(),
          )
          return
        }
        if (parsed.dock === 'right') {
          fabLeft.value = dockRight()
          fabTop.value = clamp(
            parsed.relY !== undefined ? fromRelative(0, parsed.relY).top : fabBoundsTop(),
            fabBoundsTop(), fabBoundsBottom(),
          )
          return
        }

        const { relX, relY } = parsed
        const { left, top } = fromRelative(relX ?? 1, relY ?? 1)
        fabLeft.value = clamp(left, fabBoundsLeft(), fabBoundsRight())
        fabTop.value = clamp(top, fabBoundsTop(), fabBoundsBottom())
        return
      } catch {
        localStorage.removeItem(FAB_POSITION_KEY)
      }
    }
    fabLeft.value = defaultFabLeft()
    fabTop.value = defaultFabTop()
  }

  function handleWindowResize(): void {
    panelSize.value = getPanelSize()
    initFabPosition()
    if (open.value) positionPanelNearFab()
  }

  function settleFabPosition(): void {
    // Allow snapping to half-dock on left/right edges of main content
    const dockLeftEdge = fabBoundsLeft()
    const dockRightEdge = fabBoundsRight()

    let dock: 'left' | 'right' | null = null
    if (fabLeft.value - dockLeftEdge <= FAB_SNAP_DISTANCE) {
      fabLeft.value = dockLeft()
      dock = 'left'
    } else if (dockRightEdge - fabLeft.value <= FAB_SNAP_DISTANCE) {
      fabLeft.value = dockRight()
      dock = 'right'
    } else {
      fabLeft.value = clamp(fabLeft.value, fabBoundsLeft(), fabBoundsRight())
    }
    fabTop.value = clamp(fabTop.value, fabBoundsTop(), fabBoundsBottom())
    persistFabPosition(dock)
  }

  function persistFabPosition(dock?: 'left' | 'right' | null): void {
    const { relX, relY } = toRelative(fabLeft.value, fabTop.value)
    localStorage.setItem(FAB_POSITION_KEY, JSON.stringify({ relX, relY, dock: dock ?? null }))
  }

  function toRelative(left: number, top: number): { relX: number; relY: number } {
    const maxW = Math.max(1, window.innerWidth - FAB_SIZE)
    const maxH = Math.max(1, window.innerHeight - FAB_SIZE)
    return {
      relX: left / maxW,
      relY: top / maxH,
    }
  }

  function fromRelative(relX: number, relY: number): { left: number; top: number } {
    const maxW = Math.max(1, window.innerWidth - FAB_SIZE)
    const maxH = Math.max(1, window.innerHeight - FAB_SIZE)
    return {
      left: relX * maxW,
      top: relY * maxH,
    }
  }

  function defaultFabLeft(): number {
    return dockRight()
  }

  function defaultFabTop(): number {
    return fabBoundsBottom()
  }

  function clamp(value: number, min: number, max: number): number {
    if (max < min) return min
    return Math.min(max, Math.max(min, value))
  }

  function positionPanelNearFab(): void {
    const size = panelSize.value
    const anchorCenterX = fabLeft.value + FAB_SIZE / 2
    const preferLeftSide = anchorCenterX < (SIDEBAR_WIDTH + window.innerWidth) / 2
    const nextLeft = preferLeftSide
      ? fabLeft.value
      : fabLeft.value + FAB_SIZE - size.width
    const nextTop = fabTop.value + FAB_SIZE / 2 - size.height / 2
    panelLeft.value = clamp(nextLeft, SIDEBAR_WIDTH + PANEL_GAP, window.innerWidth - size.width - PANEL_GAP)
    panelTop.value = clamp(nextTop, TITLEBAR_HEIGHT + PANEL_GAP, window.innerHeight - size.height - PANEL_GAP)
  }

  function getPanelSize(): { width: number; height: number } {
    const availableWidth = Math.max(0, window.innerWidth - SIDEBAR_WIDTH - 2 * PANEL_GAP)
    const availableHeight = Math.max(0, window.innerHeight - TITLEBAR_HEIGHT - 2 * PANEL_GAP)
    return {
      width: Math.min(availableWidth, clamp(window.innerWidth * 0.54, 340, 760)),
      height: Math.min(availableHeight, clamp(window.innerHeight * 0.64, 285, 620)),
    }
  }

  return {
    open, isFabDragging, isPanelDragging, panelHead, fabStyle, showPanel, showFab,
    panelAnimStyle, animationClass, closePanel, handleFabPointerDown,
    handleFabPointerMove, handleFabPointerUp, handleFabPointerCancel,
    handlePanelPointerDown, handlePanelPointerMove, handlePanelPointerUp,
    handlePanelPointerCancel,
  }
}
