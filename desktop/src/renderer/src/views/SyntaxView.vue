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
                    <code>instrument={{ profile.id }}</code>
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
import { computed } from 'vue'
import { CheckmarkOutline, CopyOutline, SearchOutline } from '@vicons/ionicons5'
import { NButton, NEmpty, NIcon, NInput, NSkeleton, NTabPane, NTabs, NTooltip } from 'naive-ui'
import { performanceMarkImage } from '../utils/performanceMarkImages'
import { t } from '../i18n'
import { quickStartExample, quickStartLines, quickStartLineNumbers } from '../utils/quickStartScore'
import { useSyntaxSections } from '../composables/useSyntaxSections'
import { useSyntaxCopy } from '../composables/syntax/useSyntaxCopy'
import { useSyntaxProfiles } from '../composables/syntax/useSyntaxProfiles'
import { useSyntaxSearch } from '../composables/syntax/useSyntaxSearch'
import { useSyntaxNavigation } from '../composables/syntax/useSyntaxNavigation'

const { docSections, syntaxSections, quickReferenceEntries } = useSyntaxSections()
const { copiedBlock, copyExample } = useSyntaxCopy()

const { activeProfile, loadingProfiles, profileError, orderedProfiles, loadProfiles } = useSyntaxProfiles()

const { searchQuery, normalizedQuery, searchGroups, searchResultCount } = useSyntaxSearch({ syntaxSections, orderedProfiles })

const { bodyRef, activeSection, isHighlighted, selectSection, openSearchResult } = useSyntaxNavigation({ searchQuery, activeProfile })

const activeMeta = computed(
  () => docSections.value.find((section) => section.id === activeSection.value) ?? docSections.value[0],
)

const activeTableSection = computed(
  () => syntaxSections.value.find((section) => section.id === activeSection.value) ?? null,
)
</script>

<style scoped src="../styles/SyntaxView.css"></style>
