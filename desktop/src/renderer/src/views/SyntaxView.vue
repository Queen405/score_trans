<template>
  <div class="settings-view">
    <aside
      class="sv-sidebar"
      :aria-label="t('syntax.sectionNavLabel')"
    >
      <div class="sv-sidebar-header">
        <span class="sv-sidebar-eyebrow">{{ t('syntax.eyebrow') }}</span>
        <h2>{{ t('syntax.heading') }}</h2>
      </div>

      <nav class="sv-category-list">
        <button
          v-for="section in docSections"
          :key="section.id"
          type="button"
          :class="['sv-category-button', { active: activeSection === section.id }]"
          :aria-current="activeSection === section.id ? 'page' : undefined"
          @click="selectSection(section.id)"
        >
          <n-icon size="18">
            <component :is="section.icon" />
          </n-icon>
          <span>{{ section.label }}</span>
        </button>
      </nav>
    </aside>

    <section class="sv-main syntax-main">
      <header class="sv-page-header syntax-page-header">
        <div>
          <h1>{{ activeMeta.label }}</h1>
        </div>
        <n-input
          v-model:value="searchQuery"
          class="syntax-search"
          clearable
          :placeholder="t('syntax.searchPlaceholder')"
          :aria-label="t('syntax.searchAriaLabel')"
        >
          <template #prefix>
            <n-icon :component="SearchOutline" />
          </template>
        </n-input>
      </header>

      <div
        ref="bodyRef"
        class="sv-page-body"
      >
        <div class="sv-panel-container">
          <div
            v-if="normalizedQuery"
            class="syntax-search-results"
            aria-live="polite"
          >
            <div class="syntax-search-header">
              <div>
                <p class="syntax-search-kicker">
                  {{ t('syntax.search.kicker') }}
                </p>
                <h3>{{ t('syntax.search.resultCount', { count: searchResultCount }) }}</h3>
              </div>
              <n-button
                size="small"
                quaternary
                @click="searchQuery = ''"
              >
                {{ t('syntax.search.clear') }}
              </n-button>
            </div>

            <template v-if="searchResultCount">
              <section
                v-for="group in searchGroups"
                :key="group.key"
                class="result-group"
              >
                <h4>{{ group.title }}</h4>
                <div class="result-list">
                  <button
                    v-for="item in group.items"
                    :key="item.key"
                    type="button"
                    class="result-row"
                    @click="openSearchResult(item)"
                  >
                    <mark-preview-image
                      v-if="item.sectionId === 'performance-marks' && item.markId"
                      :src="performanceMarkImage(item.profileId, item.markId)"
                      :alt="t('syntax.preview.alt', { name: item.name })"
                    >
                      <code><syntax-highlight-text
                        :text="item.syntax"
                        :query="normalizedQuery"
                      /></code>
                    </mark-preview-image>
                    <code v-else><syntax-highlight-text
                      :text="item.syntax"
                      :query="normalizedQuery"
                    /></code>
                    <span class="result-copy">
                      <strong><syntax-highlight-text
                        :text="item.name"
                        :query="normalizedQuery"
                      /></strong>
                      <span><syntax-highlight-text
                        :text="item.description"
                        :query="normalizedQuery"
                      /></span>
                    </span>
                    <span class="result-section">{{ item.sectionTitle }}</span>
                  </button>
                </div>
              </section>
            </template>

            <n-empty
              v-else
              :description="t('syntax.search.empty')"
            >
              <template #extra>
                <n-button
                  size="small"
                  @click="searchQuery = ''"
                >
                  {{ t('syntax.search.backToFull') }}
                </n-button>
              </template>
            </n-empty>
          </div>

          <div
            v-else
            class="sv-panel"
          >
            <section
              v-if="activeSection === 'quick-start'"
              class="syntax-section"
            >
              <div
                class="code-block"
                data-search-key="quick-start-example"
                :class="{ 'block-highlight': isHighlighted('quick-start-example') }"
              >
                <div class="code-toolbar">
                  <span>{{ t('syntax.codeBlock.notation') }}</span>
                  <n-tooltip>
                    <template #trigger>
                      <button
                        type="button"
                        class="copy-button"
                        :aria-label="copiedBlock === 'quick' ? t('syntax.codeBlock.copied') : t('syntax.codeBlock.copy')"
                        @click="copyExample('quick', quickStartExample)"
                      >
                        <n-icon :component="copiedBlock === 'quick' ? CheckmarkOutline : CopyOutline" />
                        {{ copiedBlock === 'quick' ? t('common.action.copied') : t('common.action.copy') }}
                      </button>
                    </template>
                    {{ copiedBlock === 'quick' ? t('syntax.codeBlock.copied') : t('syntax.codeBlock.copy') }}
                  </n-tooltip>
                </div>
                <div class="code-body">
                  <div
                    class="code-gutter"
                    aria-hidden="true"
                    v-text="quickStartLineNumbers"
                  />
                  <pre><code><span
                    v-for="(line, lineIndex) in quickStartLines"
                    :key="lineIndex"
                    class="code-line"
                  ><span
                    v-for="(token, tokenIndex) in line"
                    :key="tokenIndex"
                    :class="'code-token-' + token.type"
                  >{{ token.text }}</span></span></code></pre>
                </div>
              </div>
            </section>

            <section
              v-else-if="activeTableSection"
              class="syntax-section"
            >
              <div class="table-wrap">
                <table class="syntax-table">
                  <thead>
                    <tr>
                      <th>{{ t('syntax.table.syntax') }}</th>
                      <th>{{ t('syntax.table.meaning') }}</th>
                      <th>{{ t('syntax.table.descOrExample') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="entry in activeTableSection.entries"
                      :key="`${activeTableSection.id}-${entry.syntax}`"
                      :data-search-key="`${activeTableSection.id}-${entry.syntax}`"
                      :class="{ 'row-highlight': isHighlighted(`${activeTableSection.id}-${entry.syntax}`) }"
                    >
                      <td>
                        <code :class="{ 'multiline-syntax': entry.syntax.includes('\n') }">{{ entry.syntax }}</code>
                      </td>
                      <td>{{ entry.name }}</td>
                      <td>{{ entry.description }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <section
              v-else-if="activeSection === 'performance-marks'"
              class="syntax-section"
            >
              <div
                v-if="loadingProfiles"
                class="profile-loading"
                :aria-label="t('syntax.profiles.loading')"
              >
                <n-skeleton
                  v-for="index in 5"
                  :key="index"
                  text
                  :repeat="1"
                />
              </div>

              <div
                v-else-if="profileError"
                class="inline-state"
                role="alert"
              >
                <div>
                  <strong>{{ t('syntax.profiles.errorTitle') }}</strong>
                  <p>{{ profileError }}</p>
                </div>
                <n-button
                  size="small"
                  secondary
                  :loading="loadingProfiles"
                  @click="loadProfiles"
                >
                  {{ t('syntax.profiles.retry') }}
                </n-button>
              </div>

              <n-empty
                v-else-if="!orderedProfiles.length"
                :description="t('syntax.profiles.empty')"
              />

              <n-tabs
                v-else
                v-model:value="activeProfile"
                type="line"
                animated
              >
                <n-tab-pane
                  v-for="profile in orderedProfiles"
                  :key="profile.id"
                  :name="profile.id"
                  :tab="profile.name"
                >
                  <div class="profile-meta">
                    <span>{{ t('syntax.profiles.meta') }}</span>
                    <code>instrument={{ profileIdForText(profile.id) }}</code>
                  </div>

                  <div
                    v-if="profile.marks?.length"
                    class="table-wrap"
                  >
                    <table class="syntax-table profile-table">
                      <thead>
                        <tr>
                          <th>{{ t('syntax.table.syntax') }}</th>
                          <th>{{ t('syntax.table.technique') }}</th>
                          <th>{{ t('syntax.table.notationNote') }}</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="mark in profile.marks"
                          :key="mark.id"
                          :data-search-key="`profile-${profile.id}-${mark.id}`"
                          :class="{ 'row-highlight': isHighlighted(`profile-${profile.id}-${mark.id}`) }"
                        >
                          <td>
                            <mark-preview-image
                              :src="performanceMarkImage(profile.id, mark.id)"
                              :alt="t('syntax.preview.alt', { name: mark.name })"
                            >
                              <code>{{ mark.syntax }}</code>
                            </mark-preview-image>
                          </td>
                          <td>{{ mark.name }}</td>
                          <td>{{ mark.description }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <n-empty
                    v-else
                    :description="t('syntax.profiles.noTechnique')"
                  />

                  <div
                    v-if="profile.range_examples?.length || profile.combination_examples?.length"
                    class="profile-examples"
                  >
                    <div
                      v-if="profile.range_examples?.length"
                      class="example-list"
                    >
                      <h3>{{ t('syntax.profiles.range') }}</h3>
                      <div
                        v-for="(example, index) in profile.range_examples"
                        :key="`range-${example.syntax}`"
                        :data-search-key="`profile-${profile.id}-range-${index}`"
                        :class="['example-row', { 'row-highlight': isHighlighted(`profile-${profile.id}-range-${index}`) }]"
                      >
                        <code>{{ example.syntax }}</code>
                        <span>{{ example.description }}</span>
                      </div>
                    </div>
                    <div
                      v-if="profile.combination_examples?.length"
                      class="example-list"
                    >
                      <h3>{{ t('syntax.profiles.combination') }}</h3>
                      <div
                        v-for="(example, index) in profile.combination_examples"
                        :key="`combination-${example.syntax}`"
                        :data-search-key="`profile-${profile.id}-combination-${index}`"
                        :class="['example-row', { 'row-highlight': isHighlighted(`profile-${profile.id}-combination-${index}`) }]"
                      >
                        <code>{{ example.syntax }}</code>
                        <span>{{ example.description }}</span>
                      </div>
                    </div>
                  </div>
                </n-tab-pane>
              </n-tabs>
            </section>

            <section
              v-else-if="activeSection === 'quick-reference'"
              class="syntax-section"
            >
              <div class="table-wrap">
                <table class="syntax-table">
                  <thead>
                    <tr>
                      <th>{{ t('syntax.table.syntax') }}</th>
                      <th>{{ t('syntax.table.meaning') }}</th>
                      <th>{{ t('syntax.table.note') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="entry in quickReferenceEntries"
                      :key="`quick-${entry.syntax}`"
                    >
                      <td><code>{{ entry.syntax }}</code></td>
                      <td>{{ entry.name }}</td>
                      <td>{{ entry.description }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { CheckmarkOutline, CopyOutline, SearchOutline } from '@vicons/ionicons5'
import { useMessage } from 'naive-ui'
import { requireData } from '../api/client'
import { notationApi } from '../api/notation'
import { performanceMarkImage } from '../utils/performanceMarkImages'
import { t } from '../i18n'
import type { InstrumentProfileCatalog } from '../models/types'
import { quickStartExample, quickStartLines, quickStartLineNumbers } from '../utils/quickStartScore'
import { useSyntaxSections, type SectionId } from '../composables/useSyntaxSections'

const { docSections, syntaxSections, quickReferenceEntries } = useSyntaxSections()

interface SearchItem {
  key: string
  groupKey: string
  groupTitle: string
  sectionId: SectionId
  sectionTitle: string
  syntax: string
  name: string
  description: string
  keywords: string[]
  profileId?: string
  markId?: string
}

interface SearchGroup {
  key: string
  title: string
  items: SearchItem[]
}

const message = useMessage()
const bodyRef = ref<HTMLElement | null>(null)
const searchQuery = ref('')
const highlightKey = ref('')
let highlightTimer: ReturnType<typeof setTimeout> | null = null
let frameHandle: number | null = null
const activeSection = ref<SectionId>('quick-start')
const profiles = ref<InstrumentProfileCatalog[]>([])
const activeProfile = ref<string>('general')
const loadingProfiles = ref(true)
const profileError = ref('')
const copiedBlock = ref<string | null>(null)
let copyResetTimer: ReturnType<typeof setTimeout> | null = null

const activeMeta = computed(
  () => docSections.value.find((section) => section.id === activeSection.value) ?? docSections.value[0],
)

const activeTableSection = computed(
  () => syntaxSections.value.find((section) => section.id === activeSection.value) ?? null,
)

const normalizedQuery = computed(() => normalizeText(searchQuery.value))

const orderedProfiles = computed(() => {
  const order = ['general', 'erhu', 'ruan', 'zhongruan', 'guzheng']
  return [...profiles.value].sort(
    (left, right) => order.indexOf(left.id) - order.indexOf(right.id),
  )
})

const searchGroups = computed<SearchGroup[]>(() => {
  if (!normalizedQuery.value) return []

  const items: SearchItem[] = [
    {
      key: 'quick-start-example',
      groupKey: 'quick-start',
      groupTitle: t('syntax.quickStartExample.groupTitle'),
      sectionId: 'quick-start',
      sectionTitle: t('syntax.quickStartExample.sectionTitle'),
      syntax: 'title=卡农 …',
      name: t('syntax.quickStartExample.name'),
      description: t('syntax.quickStartExample.description'),
      keywords: [quickStartExample],
    },
    ...syntaxSections.value.flatMap((section) =>
      section.entries.map((entry) => ({
        key: `${section.id}-${entry.syntax}`,
        groupKey: section.id,
        groupTitle: section.title,
        sectionId: section.id,
        sectionTitle: section.title,
        syntax: entry.syntax,
        name: entry.name,
        description: entry.description,
        keywords: entry.keywords ?? [],
      })),
    ),
    ...orderedProfiles.value.flatMap((profile) => {
      const groupKey = `profile-${profile.id}`
      const sectionTitle = `${profile.name}${t('syntax.profiles.techniquesSuffix')}`
      const marks: SearchItem[] = (profile.marks ?? []).map((mark) => ({
        key: `${groupKey}-${mark.id}`,
        groupKey,
        groupTitle: sectionTitle,
        sectionId: 'performance-marks',
        sectionTitle,
        syntax: mark.syntax,
        name: mark.name,
        description: mark.description,
        keywords: [mark.category, mark.placement, mark.target ?? ''],
        profileId: profile.id,
  markId: mark.id,
      }))
      const rangeExamples: SearchItem[] = (profile.range_examples ?? []).map((example, index) => ({
        key: `${groupKey}-range-${index}`,
        groupKey,
        groupTitle: sectionTitle,
        sectionId: 'performance-marks',
        sectionTitle,
        syntax: example.syntax,
        name: t('syntax.profiles.range'),
        description: example.description,
        keywords: ['范围', '整小节'],
        profileId: profile.id,
      }))
      const combinationExamples: SearchItem[] = (profile.combination_examples ?? []).map(
        (example, index) => ({
          key: `${groupKey}-combination-${index}`,
          groupKey,
          groupTitle: sectionTitle,
          sectionId: 'performance-marks',
          sectionTitle,
          syntax: example.syntax,
          name: t('syntax.profiles.combination'),
          description: example.description,
          keywords: ['组合'],
          profileId: profile.id,
        }),
      )
      return [...marks, ...rangeExamples, ...combinationExamples]
    }),
  ]

  const matchingItems = items.filter((item) =>
    normalizeText([
      item.syntax,
      item.name,
      item.description,
      item.sectionTitle,
      ...item.keywords,
    ].join(' ')).includes(normalizedQuery.value),
  )

  const groups = new Map<string, SearchGroup>()
  for (const item of matchingItems) {
    const group = groups.get(item.groupKey)
    if (group) {
      group.items.push(item)
    } else {
      groups.set(item.groupKey, {
        key: item.groupKey,
        title: item.groupTitle,
        items: [item],
      })
    }
  }
  return [...groups.values()]
})

const searchResultCount = computed(() =>
  searchGroups.value.reduce((total, group) => total + group.items.length, 0),
)

onMounted(() => {
  void loadProfiles()
})

onBeforeUnmount(() => {
  if (copyResetTimer) clearTimeout(copyResetTimer)
  clearHighlight()
})

function normalizeText(value: string): string {
  return value.trim().toLocaleLowerCase('zh-CN')
}

function profileIdForText(profileId: string): string {
  return profileId === 'zhongruan' ? 'ruan' : profileId
}

async function loadProfiles(): Promise<void> {
  loadingProfiles.value = true
  profileError.value = ''
  try {
    profiles.value = await requireData(notationApi.listInstrumentProfiles())
    const preferredProfile = profiles.value.find(
      (profile) => profileIdForText(profile.id) === 'general',
    )
    if (!profiles.value.some((profile) => profile.id === activeProfile.value)) {
      activeProfile.value = preferredProfile?.id ?? profiles.value[0]?.id ?? 'general'
    }
  } catch {
    profileError.value = t('syntax.profiles.error')
  } finally {
    loadingProfiles.value = false
  }
}

function clearHighlight(): void {
  if (highlightTimer) {
    clearTimeout(highlightTimer)
    highlightTimer = null
  }
  if (frameHandle !== null) {
    window.cancelAnimationFrame(frameHandle)
    frameHandle = null
  }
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
    frameHandle = window.requestAnimationFrame(() => {
      frameHandle = null
      resolve()
    })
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

async function waitForTarget(key: string, maxFrames: number): Promise<HTMLElement | null> {
  for (let attempt = 0; attempt < maxFrames; attempt += 1) {
    const existing = findTargetElement(key)
    if (existing) return existing
    await nextFrameAsync()
  }
  return findTargetElement(key)
}

async function revealSearchTarget(key: string, needsLazyRender: boolean): Promise<void> {
  await nextTick()
  // 演奏技巧区的标签面板是懒渲染的且带切换动画，需要轮询等待其出现在 DOM 中
  const target = await waitForTarget(key, needsLazyRender ? 12 : 2)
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
  if (repeated) await nextTick()

  if (item.profileId) activeProfile.value = item.profileId
  activeSection.value = item.sectionId
  highlightKey.value = item.key
  searchQuery.value = ''
  await revealSearchTarget(item.key, item.sectionId === 'performance-marks')
}

async function copyExample(block: string, content: string): Promise<void> {
  try {
    await window.navigator.clipboard.writeText(content)
    copiedBlock.value = block
    message.success(t('syntax.message.exampleCopied'))
    if (copyResetTimer) clearTimeout(copyResetTimer)
    copyResetTimer = setTimeout(() => {
      copiedBlock.value = null
    }, 1600)
  } catch {
    message.error(t('syntax.message.copyFailed'))
  }
}
</script>

<style scoped>
.syntax-main {
  grid-template-rows: auto minmax(0, 1fr);
}

.syntax-main .sv-panel-container {
  max-width: none;
}

.syntax-search {
  width: min(280px, 100%);
  flex-shrink: 0;
}

.syntax-section {
  min-width: 0;
}

.table-wrap {
  width: 100%;
  overflow-x: auto;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}

.syntax-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 14px;
}

.syntax-table th {
  padding: 9px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-base);
  color: var(--text-tertiary);
  font-size: 13px;
  font-weight: 650;
  text-align: left;
}

.syntax-table th:first-child,
.syntax-table td:first-child {
  width: 30%;
}

.syntax-table th:nth-child(2),
.syntax-table td:nth-child(2) {
  width: 24%;
}

.syntax-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-light);
  color: var(--text-secondary);
  line-height: 1.55;
  vertical-align: top;
}

.syntax-table tr:last-child td {
  border-bottom: 0;
}

.syntax-table tbody tr {
  transition: background 0.12s ease;
}

.syntax-table tbody tr:hover {
  background: var(--accent-light);
}

.syntax-table td:nth-child(2) {
  color: var(--text-primary);
  font-weight: 600;
}

code {
  font-family: 'Cascadia Code', 'Consolas', monospace;
}

.syntax-table code,
.profile-meta code,
.example-row code,
.result-row code {
  display: inline-block;
  max-width: 100%;
  padding: 2px 5px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.syntax-table .multiline-syntax {
  white-space: pre-wrap;
}

.code-block {
  --example-toolbar: #edf0f2;
  --example-gutter: #f3f4f5;
  --example-border: #cfd4d9;
  --example-comment: #42733e;
  --example-metadata: #234ab1;
  --example-string: #985026;
  overflow: hidden;
  border: 1px solid var(--example-border);
  border-radius: 2px;
  background: var(--bg-base);
  color: var(--text-primary);
}

.theme-dark .code-block {
  --example-toolbar: var(--bg-elevated);
  --example-gutter: var(--bg-elevated);
  --example-border: var(--border);
  --example-comment: #93b771;
  --example-metadata: #8cbaff;
  --example-string: #e0ab89;
}

.code-toolbar {
  display: flex;
  min-height: 30px;
  align-items: center;
  justify-content: space-between;
  padding: 0 6px 0 12px;
  border-bottom: 1px solid var(--example-border);
  background: var(--example-toolbar);
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 600;
}

.copy-button {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0 6px;
  border: 0;
  border-radius: 3px;
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-weight: 400;
  cursor: pointer;
  transition:
    color 0.15s ease,
    background 0.15s ease,
    transform 0.1s ease;
}

.copy-button:hover {
  background: color-mix(in srgb, var(--text-primary) 8%, transparent);
  color: var(--text-primary);
}

.copy-button:active {
  transform: scale(0.96);
}

.copy-button :deep(svg) {
  width: 15px;
  height: 15px;
}

.code-body {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  font: 13px/20px 'Cascadia Code', 'Consolas', monospace;
}

.code-gutter {
  min-width: 4ch;
  padding: 8px 8px 10px;
  border-inline-end: 1px solid var(--example-border);
  background: var(--example-gutter);
  color: var(--text-tertiary);
  text-align: end;
  white-space: pre;
  user-select: none;
}

.code-body pre {
  margin: 0;
  padding: 8px 10px 10px;
  overflow-x: auto;
  font: inherit;
  white-space: pre;
}

.code-body code {
  font: inherit;
}

.code-line {
  display: block;
  min-height: 1lh;
}

.code-token-comment { color: var(--example-comment); }
.code-token-metadata { color: var(--example-metadata); }
.code-token-string { color: var(--example-string); }

.profile-loading {
  display: grid;
  gap: 14px;
  padding: 12px 0;
}

.inline-state {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 16px 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}

.inline-state strong {
  font-size: 15px;
}

.inline-state p {
  margin: 4px 0 0;
  color: var(--text-tertiary);
  font-size: 14px;
}

.profile-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 2px 0 14px;
  color: var(--text-tertiary);
  font-size: 13px;
}

.profile-examples {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 28px;
  margin-top: 24px;
}

.example-list h3,
.result-group h4 {
  margin: 0 0 10px;
  color: var(--text-primary);
  font-size: 14px;
  font-weight: 650;
}

.example-row {
  display: grid;
  grid-template-columns: minmax(100px, 36%) minmax(0, 1fr);
  gap: 12px;
  padding: 9px 0;
  border-top: 1px solid var(--border-light);
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.55;
}

.profile-table th:first-child,
.profile-table td:first-child {
  width: 25%;
}

.profile-table th:nth-child(2),
.profile-table td:nth-child(2) {
  width: 25%;
}

.syntax-search-results {
  padding-top: 4px;
}

.syntax-search-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}

.syntax-search-kicker {
  margin: 0 0 6px;
  color: var(--text-tertiary);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.syntax-search-header h3 {
  margin: 0;
  font-size: 21px;
  font-weight: 680;
  line-height: 1.35;
}

.result-group {
  padding: 24px 0 6px;
}

.result-list {
  border-top: 1px solid var(--border);
}

.result-row {
  display: grid;
  width: 100%;
  grid-template-columns: minmax(130px, 25%) minmax(0, 1fr) minmax(90px, 18%);
  align-items: start;
  gap: 16px;
  padding: 12px;
  border: 0;
  border-bottom: 1px solid var(--border-light);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.12s ease;
}

.result-row:hover {
  background: var(--accent-light);
}

.result-copy {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.result-copy strong {
  font-size: 14px;
  font-weight: 650;
}

.result-copy span,
.result-section {
  color: var(--text-tertiary);
  font-size: 13px;
  line-height: 1.5;
}

.result-section {
  text-align: right;
}

.result-row:focus-visible,
.copy-button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

:deep(.n-tabs-nav) {
  margin-bottom: 12px;
}

@keyframes row-flash {
  0%,
  55% {
    background-color: var(--accent-light);
  }
  100% {
    background-color: transparent;
  }
}

@keyframes block-flash {
  0%,
  55% {
    box-shadow: 0 0 0 3px var(--accent-light);
  }
  100% {
    box-shadow: none;
  }
}

.syntax-table tbody tr.row-highlight td {
  animation: row-flash 2.4s ease-out forwards;
}

.syntax-table tbody tr.row-highlight td:first-child,
.example-row.row-highlight {
  box-shadow: inset 3px 0 0 var(--accent);
}

.example-row.row-highlight {
  animation: row-flash 2.4s ease-out forwards;
}

.code-block.block-highlight {
  animation: block-flash 2.4s ease-out forwards;
}

:deep(.n-tabs-tab) {
  font-size: 14px;
}

:deep(.n-button__content),
:deep(.n-base-selection-label) {
  font-size: 14px;
}

:deep(.n-empty) {
  padding: 32px 0;
}

@media (max-width: 820px) {
  .syntax-page-header {
    flex-direction: column;
    align-items: stretch;
    gap: 16px;
  }

  .syntax-search {
    max-width: none;
  }

  .profile-examples {
    grid-template-columns: 1fr;
    gap: 22px;
  }

  .result-row {
    grid-template-columns: minmax(100px, 34%) minmax(0, 1fr);
    gap: 10px;
  }

  .result-section {
    display: none;
  }

  .syntax-search-header {
    align-items: flex-start;
    flex-direction: column;
  }
}

@media (max-width: 620px) {
  .syntax-table {
    font-size: 13.5px;
  }

  .syntax-table th,
  .syntax-table td {
    padding: 8px;
  }

  .syntax-table th:first-child,
  .syntax-table td:first-child {
    width: 34%;
  }

  .syntax-table th:nth-child(2),
  .syntax-table td:nth-child(2) {
    width: 25%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .copy-button,
  .syntax-table tbody tr,
  .result-row {
    transition: none;
  }

  /* 关闭动画但保留静态高亮，直到定时器清除 */
  .syntax-table tbody tr.row-highlight td,
  .example-row.row-highlight {
    animation: none;
    background-color: var(--accent-light);
  }

  .code-block.block-highlight {
    animation: none;
    box-shadow: 0 0 0 3px var(--accent-light);
  }
}
</style>
