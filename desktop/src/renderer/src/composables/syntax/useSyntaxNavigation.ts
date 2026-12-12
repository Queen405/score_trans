import { nextTick, onBeforeUnmount, ref } from 'vue'
import { type SectionId } from '../useSyntaxSections'
import type { Ref } from 'vue'
import type { SearchItem } from './useSyntaxSearch'

interface SyntaxNavigationOptions {
  searchQuery: Ref<string>
  activeProfile: Ref<string>
}

/** 章节跳转和搜索定位共享高亮状态。只允许最后一次跳转调整滚动位置。 */
export function useSyntaxNavigation({ searchQuery, activeProfile }: SyntaxNavigationOptions) {
  const bodyRef = ref<HTMLElement | null>(null)
  const highlightKey = ref('')
  let highlightTimer: ReturnType<typeof setTimeout> | null = null
  let generation = 0
  const activeSection = ref<SectionId>('quick-start')

  function clearHighlight(): void {
    if (highlightTimer) {
      clearTimeout(highlightTimer)
      highlightTimer = null
    }
    generation += 1
    highlightKey.value = ''
  }

  function scheduleHighlightClear(): void {
    if (highlightTimer) clearTimeout(highlightTimer)
    highlightTimer = setTimeout(() => {
      highlightTimer = null
      highlightKey.value = ''
    }, 2600)
  }

  function isHighlighted(key: string): boolean {
    return highlightKey.value === key
  }

  function scrollBodyToTop(): void {
    bodyRef.value?.scrollTo({ top: 0 })
  }

  function selectSection(sectionId: SectionId): void {
    clearHighlight()
    activeSection.value = sectionId
    searchQuery.value = ''
    scrollBodyToTop()
  }

  function nextFrameAsync(): Promise<void> {
    return new Promise((resolve) => {
      window.requestAnimationFrame(() => resolve())
    })
  }

  function findTargetElement(key: string): HTMLElement | null {
    const body = bodyRef.value
    if (!body || !key) return null
    // 不使用 CSS 属性选择器：item.key 含 \ $ ( ) 等字符，反斜杠会被当作转义符
    for (const node of Array.from(body.querySelectorAll<HTMLElement>('[data-search-key]'))) {
      if (node.dataset.searchKey === key) return node
    }
    return null
  }

  async function waitForTarget(key: string, maxFrames: number, request: number): Promise<HTMLElement | null> {
    for (let attempt = 0; attempt < maxFrames; attempt += 1) {
      if (request !== generation) return null
      const existing = findTargetElement(key)
      if (existing) return existing
      await nextFrameAsync()
    }
    return findTargetElement(key)
  }

  async function revealSearchTarget(key: string, needsLazyRender: boolean, request: number): Promise<void> {
    await nextTick()
    // 演奏技巧区的标签面板是懒渲染的且带切换动画，需要轮询等待其出现在 DOM 中
    const target = await waitForTarget(key, needsLazyRender ? 12 : 2, request)
    if (request !== generation) return
    if (!target) {
      scrollBodyToTop()
      scheduleHighlightClear()
      return
    }
    target.scrollIntoView({ block: 'center', behavior: 'smooth' })
    scheduleHighlightClear()
  }

  async function openSearchResult(item: SearchItem): Promise<void> {
    // 重复点击同一项时先渲染一帧（移除高亮类），保证动画能够重播
    const repeated = highlightKey.value === item.key
    clearHighlight()
    const request = generation
    if (repeated) await nextTick()
    if (request !== generation) return

    if (item.profileId) activeProfile.value = item.profileId
    activeSection.value = item.sectionId
    highlightKey.value = item.key
    searchQuery.value = ''
    await revealSearchTarget(item.key, item.sectionId === 'performance-marks', request)
  }

  onBeforeUnmount(clearHighlight)

  return { bodyRef, activeSection, isHighlighted, selectSection, openSearchResult }
}
