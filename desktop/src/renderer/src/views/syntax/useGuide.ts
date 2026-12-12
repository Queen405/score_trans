import { computed, nextTick, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { locale, type LocaleCode } from '../../i18n'
import { groupsFor, guideEntry, messages, pageFor, relatedEntries, searchGuide } from './guide'
import type { GuidePage, GroupId, GuideEntry } from './guide'
import type { EntryId } from './catalog'

interface ReadingPosition {
  selection?: EntryId
  filter?: GroupId
  collapsed: Set<GroupId>
  scrollTop: number
}

function position(selection?: EntryId): ReadingPosition {
  return { selection, collapsed: new Set(), scrollTop: 0 }
}

export function useGuide() {
  const message = useMessage()
  const language = ref<LocaleCode>(locale.value)
  const labels = computed(() => messages[language.value])
  const list = ref<HTMLElement>()
  const page = ref<GuidePage>('ref')
  const query = ref('')
  const search = computed(() => query.value.trim().toLowerCase())
  const intro = computed(() => page.value === 'start' && !search.value)

  const bookmarks = new Map<GuidePage, ReadingPosition>()
  const reading = ref(position('slur'))
  const matches = ref(position())
  const current = computed(() => search.value ? matches.value : reading.value)
  const groups = computed(() => searchGuide(search.value, page.value))
  const filtered = computed(() => groups.value.filter(g => !current.value.filter || current.value.filter === g.id))
  const visible = computed(() => filtered.value.flatMap(
    group => current.value.collapsed.has(group.id) ? [] : group.ids,
  ))
  const selected = computed(() => {
    if (intro.value) return 'quickStart'
    const id = current.value.selection
    return id && visible.value.includes(id) ? id : visible.value[0]
  })

  function entry(id: EntryId) {
    return guideEntry(id, language.value, page.value === 'ref' && !search.value)
  }
  const detail = computed(() => selected.value && entry(selected.value))
  const related = computed(() => selected.value ? relatedEntries(selected.value).map(entry) : [])
  const rows = computed(() => filtered.value.map(group => ({
    id: group.id,
    title: labels.value.sections[group.id],
    entries: group.ids.map(entry),
    collapsed: current.value.collapsed.has(group.id),
  })))

  function scrollTo(top: number) {
    void nextTick(() => {
      if (list.value) list.value.scrollTop = top
    })
  }

  function reveal() {
    void nextTick(() => {
      const item = list.value?.querySelector<HTMLElement>('.entry.sel')
      if (!item || !list.value) return
      const rect = item.getBoundingClientRect()
      const bounds = list.value.getBoundingClientRect()
      const header = list.value.querySelector('.hrow')!.clientHeight
      const group = item.parentElement!.querySelector('.groupbar')!.clientHeight
      if (rect.top < bounds.top + header + group || rect.bottom > bounds.bottom) {
        item.scrollIntoView({ block: 'center' })
      }
    })
  }

  watch(locale, value => { language.value = value })
  watch(language, reveal)
  watch(search, (value, last) => {
    if (!last && value) reading.value.scrollTop = list.value?.scrollTop ?? 0
    matches.value = position()
    scrollTo(value ? 0 : reading.value.scrollTop)
  }, { flush: 'sync' })

  function open(target: GuidePage, id?: EntryId) {
    if (!search.value) reading.value.scrollTop = list.value?.scrollTop ?? 0
    bookmarks.set(page.value, reading.value)
    query.value = ''
    page.value = target
    reading.value = bookmarks.get(target) ?? position()
    if (id) {
      reading.value.selection = id
      reading.value.filter = undefined
      const group = groupsFor(target).find(g => g.ids.includes(id))
      if (group) reading.value.collapsed.delete(group.id)
    }
    scrollTo(reading.value.scrollTop)
    if (id) reveal()
  }

  function jump(id: EntryId) {
    open(pageFor(id, page.value), id)
  }

  function filterBy(id?: GroupId) {
    current.value.filter = id
    current.value.collapsed.clear()
    scrollTo(0)
  }

  function fold(id?: GroupId) {
    const folded = current.value.collapsed
    if (id) {
      if (!folded.delete(id)) folded.add(id)
    } else {
      if (visible.value.length) filtered.value.forEach(g => folded.add(g.id))
      else folded.clear()
      scrollTo(0)
    }
  }

  function choose(id: EntryId) {
    current.value.selection = id
    reveal()
  }

  function move(direction: number) {
    if (!selected.value || intro.value) return
    const next = visible.value[visible.value.indexOf(selected.value) + direction]
    if (next) choose(next)
  }

  async function copy(item: GuideEntry) {
    try {
      await navigator.clipboard.writeText(item.example)
      message.success(labels.value.copied)
    } catch {
      message.error(labels.value.copyError)
    }
  }

  return {
    language, labels, list, page, query, search, intro, current, groups, rows,
    visible, selected, detail, related, open, jump, filterBy, fold, choose, move, copy, reveal,
  }
}
