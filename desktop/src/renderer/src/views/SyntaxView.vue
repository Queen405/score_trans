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
import MarkPreviewImage from '../components/MarkPreviewImage.vue'
import SyntaxHighlightText from '../components/SyntaxHighlightText.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { CheckmarkOutline, CopyOutline, SearchOutline } from '@vicons/ionicons5'
import { NButton, NEmpty, NIcon, NInput, NSkeleton, NTabPane, NTabs, NTooltip, useMessage } from 'naive-ui'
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

<style scoped src="../styles/SyntaxView.css"></style>
