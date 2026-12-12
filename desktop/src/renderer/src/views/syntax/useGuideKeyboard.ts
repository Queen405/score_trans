import { onMounted, onUnmounted, type Ref } from 'vue'
import type { EntryId } from './catalog'
import type { useGuide } from './useGuide'
import { guideShortcut } from './guideShortcut'

interface GuideKeyboard {
  active: () => boolean
  root: Ref<HTMLElement | undefined>
  input: Ref<HTMLInputElement | undefined>
  filterOpen: Ref<boolean>
  focusSearch: () => void
  toggleLeft: () => void
  escapeGuide: (target: HTMLElement) => void
  pick: (id: EntryId) => void
}

function ownsKey(ui: GuideKeyboard, target: EventTarget | null): target is HTMLElement {
  if (!ui.active() || document.querySelector('dialog[open]') || !(target instanceof HTMLElement)) return false
  return target === document.body || !!ui.root.value?.contains(target) || !!target.closest('.sidebar')
}

function step({ move, list }: ReturnType<typeof useGuide>, action: 'next' | 'previous', target: HTMLElement): void {
  move(action === 'next' ? 1 : -1)
  if (target.closest('.entry')) list.value?.focus({ preventScroll: true })
}

export function useGuideKeyboard(guide: ReturnType<typeof useGuide>, ui: GuideKeyboard): void {
  const { intro, selected, list, detail, copy } = guide
  function onKey(event: KeyboardEvent): void {
    const target = event.target
    if (!ownsKey(ui, target)) return
    const action = guideShortcut(event, {
      filterOpen: ui.filterOpen.value, intro: intro.value, inSearch: target === ui.input.value,
      canPick: [document.body, ui.input.value, list.value].includes(target),
    })
    if (!action) return
    switch (action) {
      case 'search':
        ui.focusSearch()
        break
      case 'sidebar':
        ui.toggleLeft()
        break
      case 'copy':
        if (!detail.value) return
        void copy(detail.value)
        break
      case 'escape':
        ui.escapeGuide(target)
        break
      case 'pick':
        if (!selected.value) return
        list.value?.focus()
        ui.pick(selected.value)
        break
      default:
        step(guide, action, target)
    }
    event.preventDefault()
  }
  onMounted(() => window.addEventListener('keydown', onKey, true))
  onUnmounted(() => window.removeEventListener('keydown', onKey, true))
}
