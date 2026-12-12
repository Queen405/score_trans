interface GuideFocus {
  filterOpen: boolean
  intro: boolean
  inSearch: boolean
  canPick: boolean
}

type GuideAction = 'search' | 'sidebar' | 'copy' | 'escape' | 'next' | 'previous' | 'pick'

function command(key: string, shift: boolean): GuideAction | null {
  if (key === 'f') return 'search'
  if (key === 'b') return 'sidebar'
  if (key === 'c' && shift) return 'copy'
  return null
}

/** 下拉菜单优先处理选择与关闭，输入法选词期间不接管键盘。 */
export function guideShortcut(event: KeyboardEvent, focus: GuideFocus): GuideAction | null {
  if (event.isComposing || event.defaultPrevented) return null
  const key = event.key.toLowerCase()
  if (focus.filterOpen && ['escape', 'arrowup', 'arrowdown', 'enter'].includes(key)) return null
  const shortcut = event.metaKey || event.ctrlKey ? command(key, event.shiftKey) : null
  if (shortcut) return shortcut
  return navigation(key, focus)
}

function navigation(key: string, focus: GuideFocus): GuideAction | null {
  if (key === '/' && !focus.inSearch) return 'search'
  if (key === 'escape') return 'escape'
  if (focus.intro) return null
  if (key === 'arrowdown') return 'next'
  if (key === 'arrowup') return 'previous'
  if (key === 'enter' && focus.canPick) return 'pick'
  return null
}
