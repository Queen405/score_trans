<template>
  <div
    ref="root"
    class="syntax-guide"
    :class="{ 'no-left': !left, 'no-right': !showInfo }"
    :style="{ '--side': sizes.nav.width + 'px', '--detail': sizes.info.width + 'px' }"
    :lang="language"
  >
    <aside
      v-show="left"
      id="syntax-directory"
      class="guide-nav"
    >
      <PaneDivider
        class="resize-left"
        :label="labels.resizeNav"
        :size="sizes.nav"
        :direction="1"
        @resize="preferred.nav = $event"
      />
      <h1>{{ labels.heading }}</h1>
      <nav
        class="navscroll"
        :aria-label="labels.sectionsTitle"
      >
        <template
          v-for="section in sections"
          :key="section.id"
        >
          <button
            v-if="section.id === 'metadata'"
            class="navlabel"
            :aria-expanded="directory"
            @click="directory = !directory"
          >
            <NIcon
              :component="directory ? ChevronDownOutline : ChevronForwardOutline"
              :size="13"
            />
            {{ labels.sectionsTitle }}
          </button>
          <button
            v-if="directory || section.id === 'start' || section.id === 'ref'"
            class="navitem"
            :class="{ sel: page === section.id }"
            :aria-current="page === section.id ? 'page' : undefined"
            @click="navigate(section.id)"
          >
            <NIcon
              :component="icons[section.id]"
              :size="18"
            />
            <span>{{ labels.sections[section.id] }}</span>
            <span
              v-if="section.count"
              class="navcount"
            >{{ section.count }}</span>
          </button>
        </template>
      </nav>
      <div class="guide-options">
        <button
          :title="labels.switchLanguage"
          :lang="language === 'zh-CN' ? 'en' : 'zh-CN'"
          @click="language = language === 'zh-CN' ? 'en-US' : 'zh-CN'"
        >
          <NIcon :component="LanguageOutline" />
          {{ labels.language }}
        </button>
        <button
          class="icon-button"
          :title="labels.keys"
          :aria-label="labels.keys"
          @click="help?.showModal()"
        >
          <NIcon :component="KeypadOutline" />
        </button>
      </div>
    </aside>
    <button
      v-if="left && mobile"
      class="nav-backdrop"
      :aria-label="labels.hideNav"
      @click="left = false"
    />
    <div class="guide-main">
      <div class="toolbar">
        <button
          v-if="!left"
          class="show-directory"
          :title="labels.showNav + ' (' + modKey + '+B)'"
          aria-controls="syntax-directory"
          aria-expanded="false"
          @click="toggleLeft"
        >
          <PanelIcon />
          {{ labels.showNav }}
        </button>
        <label class="search">
          <NIcon
            :component="SearchOutline"
            :size="18"
          />
          <input
            ref="input"
            v-model="query"
            type="text"
            spellcheck="false"
            autocomplete="off"
            :placeholder="labels.placeholder"
            :aria-label="labels.search"
          >
          <button
            v-if="query"
            class="icon-button"
            :title="labels.clear + ' (Esc)'"
            :aria-label="labels.clear"
            @click.prevent="clearSearch"
          >
            <NIcon :component="CloseOutline" />
          </button>
          <span
            v-else
            class="key"
          ><kbd>{{ modKey }}</kbd><kbd>F</kbd></span>
        </label>
        <NDropdown
          v-if="groups.length > 1"
          v-model:show="filterOpen"
          trigger="click"
          :options="filters"
          :value="current.filter || 'all'"
          @select="selectFilter"
        >
          <button
            class="filter"
            :title="filterLabel"
            :aria-label="filterLabel"
            :aria-expanded="filterOpen"
          >
            <NIcon :component="FunnelOutline" />
            <span>{{ filterLabel }}</span>
            <NIcon
              :component="ChevronDownOutline"
              :size="12"
            />
          </button>
        </NDropdown>
        <button
          v-if="rows.length"
          class="icon-button collapse"
          :title="visible.length ? labels.collapse : labels.expand"
          :aria-label="visible.length ? labels.collapse : labels.expand"
          @click="fold()"
        >
          <svg
            width="18"
            height="18"
            viewBox="0 0 18 18"
            fill="none"
            stroke="currentColor"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path
              :d="visible.length ? 'M9 1v5M6 3l3 3 3-3M9 17v-5m-3 3 3-3 3 3' : 'M9 6V1M6 4l3-3 3 3M9 12v5m-3-3 3 3 3-3'"
            />
            <path d="M2 9h14" />
          </svg>
        </button>
        <button
          v-if="!intro"
          class="icon-button"
          :class="{ on: right }"
          :title="right ? labels.hideDetails : labels.showDetails"
          :aria-label="right ? labels.hideDetails : labels.showDetails"
          :aria-pressed="right"
          @click="toggleRight"
        >
          <PanelIcon class="flip" />
        </button>
      </div>
      <div class="stage">
        <section
          class="list"
          :aria-label="labels.listLabel"
        >
          <div
            ref="list"
            class="guide-scroll"
            tabindex="0"
            :aria-label="labels.listLabel"
          >
            <article
              v-if="intro && detail"
              class="guide"
            >
              <h2>{{ labels.sections.start }}</h2>
              <p>{{ labels.intro }}</p>
              <GuideExample
                :entry="detail"
                :labels="labels"
                :active="active"
                @copy="copy(detail)"
              />
              <ol>
                <li
                  v-for="[title, body] in labels.steps"
                  :key="title"
                >
                  <strong>{{ title }}</strong>
                  <p><GuideText :text="body" /></p>
                </li>
              </ol>
              <GuideLinks
                :title="labels.guideLinks"
                :entries="related"
                @jump="follow"
              />
            </article>
            <template v-else-if="rows.length">
              <div class="grid hrow">
                <span>{{ labels.name }}</span>
                <span>{{ labels.notation }}</span>
                <span>{{ labels.description }}</span>
              </div>
              <section
                v-for="group in rows"
                :key="group.id"
              >
                <button
                  class="groupbar"
                  :aria-expanded="!group.collapsed"
                  @click="fold(group.id)"
                >
                  <NIcon
                    :component="group.collapsed ? ChevronForwardOutline : ChevronDownOutline"
                    :size="14"
                  />
                  {{ group.title }}
                  <small>{{ group.entries.length }}</small>
                </button>
                <template v-if="!group.collapsed">
                  <div
                    v-for="item in group.entries"
                    :key="item.id"
                    class="grid entry"
                    :data-entry="item.id"
                    :class="{ sel: selected === item.id }"
                    @click="pick(item.id, $event)"
                  >
                    <button
                      class="nm"
                      :aria-pressed="selected === item.id"
                      :tabindex="selected === item.id ? 0 : -1"
                    >
                      <SyntaxHighlightText
                        :text="item.name"
                        :query="search"
                      />
                    </button>
                    <code><SyntaxHighlightText
                      :text="item.notation"
                      :query="search"
                    /></code>
                    <SyntaxHighlightText
                      class="summary"
                      :text="item.profile && search ? item.profile + ' · ' + item.summary : item.summary"
                      :query="search"
                    />
                    <button
                      class="icon-button"
                      :title="labels.copy"
                      :aria-label="labels.copy + ' · ' + item.name"
                      :tabindex="selected === item.id ? 0 : -1"
                      @click.stop="copy(item)"
                    >
                      <NIcon :component="CopyOutline" />
                    </button>
                  </div>
                </template>
              </section>
            </template>
            <div
              v-else
              class="empty"
              role="status"
            >
              <NIcon
                :component="SearchOutline"
                :size="28"
              />
              <strong>{{ labels.noResults }}</strong>
              <span>{{ labels.hint }}</span>
              <button
                class="textAct"
                @click="clearSearch"
              >
                {{ labels.clear }}
              </button>
            </div>
          </div>
        </section>
        <button
          v-if="drawer && showInfo"
          class="veil"
          :aria-label="labels.hideDetails"
          @click="right = false"
        />
        <aside
          v-if="showInfo"
          class="info"
          :aria-label="labels.detailLabel"
        >
          <PaneDivider
            class="resize-right"
            :label="labels.resizeDetails"
            :size="sizes.info"
            :direction="-1"
            @resize="preferred.info = $event"
          />
          <div
            ref="inspector"
            class="inspector"
          >
            <template v-if="detail">
              <h2>
                <span
                  v-if="detail.profile"
                  class="instrument"
                >{{ detail.profile }} · </span>{{ detail.name }}
              </h2>
              <p class="description">
                <GuideText :text="detail.description" />
              </p>
              <GuideExample
                :entry="detail"
                :labels="labels"
                :active="active"
                @copy="copy(detail)"
              />
              <GuideLinks
                :title="labels.related"
                :entries="related"
                @jump="follow"
              />
            </template>
            <div
              v-else
              class="empty"
            >
              <NIcon
                :component="BookOutline"
                :size="26"
              />
              {{ rows.length ? labels.empty : labels.noPreview }}
            </div>
          </div>
        </aside>
      </div>
    </div>
    <dialog
      ref="help"
      class="help"
      :aria-label="labels.keys"
      @click.self="help?.close()"
    >
      <div class="dlg-top">
        <strong>{{ labels.keys }}</strong>
        <button
          class="icon-button"
          :aria-label="labels.close"
          @click="help?.close()"
        >
          <NIcon :component="CloseOutline" />
        </button>
      </div>
      <div
        v-for="[label, keys] in shortcuts"
        :key="label"
        class="hotkeys"
      >
        {{ label }}
        <div class="key">
          <kbd
            v-for="key in keys.split(' ')"
            :key="key"
          >{{ key }}</kbd>
        </div>
      </div>
    </dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { NDropdown, NIcon } from 'naive-ui'
import {
  BookOutline, ChevronDownOutline, ChevronForwardOutline, CloseOutline, ColorWandOutline,
  CopyOutline, CreateOutline, DocumentTextOutline, FlashOutline, FunnelOutline, GridOutline,
  KeypadOutline, LanguageOutline, LayersOutline, MusicalNotesOutline, SearchOutline, TextOutline, TimerOutline,
} from '@vicons/ionicons5'
import SyntaxHighlightText from '../components/SyntaxHighlightText.vue'
import PaneDivider from '../components/PaneDivider.vue'
import GuideExample from './syntax/GuideExample.vue'
import GuideLinks from './syntax/GuideLinks.vue'
import GuideText from './syntax/GuideText.vue'
import PanelIcon from '../components/PanelIcon.vue'
import { useGuide } from './syntax/useGuide'
import { chapterPages, groupsFor, panelSizes, type GuidePage, type GroupId } from './syntax/guide'
import type { EntryId } from './syntax/catalog'

const props = defineProps<{ active: boolean }>()
const {
  language, labels, list, page, query, search, intro, current, groups, rows,
  visible, selected, detail, related, open, jump, filterBy, fold, choose, move, copy, reveal,
} = useGuide()

const icons = {
  start: FlashOutline, ref: GridOutline, metadata: DocumentTextOutline, notes: MusicalNotesOutline,
  duration: TimerOutline, measures: LayersOutline, expression: CreateOutline, lyrics: TextOutline, tech: ColorWandOutline,
}
const sections = (['start', 'ref', ...chapterPages] as const).map(id => ({
  id, count: groupsFor(id).reduce((sum, group) => sum + group.ids.length, 0),
}))

const root = ref<HTMLElement>()
const input = ref<HTMLInputElement>()
const inspector = ref<HTMLElement>()
const help = ref<InstanceType<typeof window.HTMLDialogElement>>()
const directory = ref(true)
const filterOpen = ref(false)
const width = ref(window.innerWidth)
const mobile = computed(() => width.value <= 780)
const drawer = computed(() => width.value <= 1050)
const left = ref(!mobile.value)
const right = ref(!drawer.value)
const showInfo = computed(() => !intro.value && right.value)
const preferred = reactive<{ nav?: number; info?: number }>({})
const areaWidth = ref(width.value)
const sizes = computed(() => panelSizes(areaWidth.value, width.value, left.value, showInfo.value, preferred))
const filterLabel = computed(() => current.value.filter ? labels.value.sections[current.value.filter]
  : page.value === 'tech' && !search.value ? labels.value.allInstruments : labels.value.allSections)
const filters = computed(() => [
  { key: 'all', label: labels.value.all },
  ...groups.value.map(({ id }) => ({ key: id, label: labels.value.sections[id] })),
])
const modKey = window.navigator.platform.startsWith('Mac') ? '⌘' : 'Ctrl'
const shortcuts = computed(() => [
  [labels.value.search, modKey + ' F'],
  [labels.value.navKey, modKey + ' B'],
  [labels.value.stepKey, '↑ ↓'],
  [labels.value.detailKey, 'Enter'],
  [labels.value.copy, modKey + ' Shift C'],
  [labels.value.clearKey, 'Esc'],
])

function selectFilter(key: GroupId | 'all') {
  filterBy(key === 'all' ? undefined : key)
}

function toggleLeft() {
  left.value = !left.value
  if (mobile.value) right.value = false
}

function toggleRight() {
  right.value = !right.value
  if (right.value) reveal()
}

function navigate(id: GuidePage) {
  if (mobile.value) left.value = false
  if (drawer.value) right.value = false
  open(id)
}

function follow(id: EntryId) {
  right.value = true
  jump(id)
}

function pick(id: EntryId, event?: MouseEvent) {
  const selection = window.getSelection()
  if (event && selection && !selection.isCollapsed &&
      (event.currentTarget as HTMLElement).contains(selection.anchorNode)) return
  right.value = true
  choose(id)
}

function clearSearch() {
  query.value = ''
  input.value?.focus()
}

function onKey(event: KeyboardEvent) {
  if (!props.active || event.isComposing || event.defaultPrevented || document.querySelector('dialog[open]')) return
  // The dropdown owns arrows, Enter and Escape while it is open.
  if (filterOpen.value && ['Escape', 'ArrowUp', 'ArrowDown', 'Enter'].includes(event.key)) return
  const target = event.target as HTMLElement
  if (target !== document.body && !root.value?.contains(target) && !target.closest('.sidebar')) return
  const key = event.key.toLowerCase()
  const ctrl = event.metaKey || event.ctrlKey
  if ((ctrl && key === 'f') || (key === '/' && target !== input.value)) {
    filterOpen.value = false
    if (mobile.value) left.value = false
    if (drawer.value) right.value = false
    input.value?.select()
  } else if (ctrl && key === 'b') {
    toggleLeft()
  } else if (ctrl && event.shiftKey && key === 'c' && detail.value) {
    void copy(detail.value)
  } else if (key === 'escape') {
    if (mobile.value && left.value) left.value = false
    else if (drawer.value && right.value) right.value = false
    else if (query.value) query.value = ''
    else if (target === input.value) input.value.blur()
    else right.value = false
  } else if (!intro.value && (key === 'arrowdown' || key === 'arrowup')) {
    move(key === 'arrowdown' ? 1 : -1)
    if (target.closest('.entry')) list.value?.focus({ preventScroll: true })
  } else if (key === 'enter' && selected.value && !intro.value &&
    (target === document.body || target === input.value || target === list.value)) {
    list.value?.focus()
    pick(selected.value)
  } else return
  event.preventDefault()
}

function measure() {
  width.value = window.innerWidth
  if (root.value?.clientWidth) areaWidth.value = root.value.clientWidth
}

watch(mobile, value => { left.value = !value })
watch(drawer, value => { right.value = !value })
watch(search, value => { if (value && drawer.value) right.value = false })
watch(selected, () => { if (inspector.value) inspector.value.scrollTop = 0 })
watch([page, language, left, () => props.active], () => {
  filterOpen.value = false
  if (props.active) measure()
  else help.value?.close()
}, { flush: 'post' })

onMounted(() => {
  measure()
  window.addEventListener('resize', measure)
  window.addEventListener('keydown', onKey, true)
})
onUnmounted(() => {
  window.removeEventListener('resize', measure)
  window.removeEventListener('keydown', onKey, true)
})
</script>

<style src="./syntax/guide.css"></style>
