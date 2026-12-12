import { computed, ref } from 'vue'
import { t } from '../../i18n'
import type { InstrumentProfileCatalog } from '../../models/types'
import { quickStartExample } from '../../utils/quickStartScore'
import type { useSyntaxSections, SectionId } from '../useSyntaxSections'
import type { Ref } from 'vue'

interface SyntaxSearchOptions {
  syntaxSections: ReturnType<typeof useSyntaxSections>['syntaxSections']
  orderedProfiles: Ref<InstrumentProfileCatalog[]>
}

export interface SearchItem {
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

/** 章节或乐器数据变化时重建索引，输入关键词时仅筛选和分组。 */
export function useSyntaxSearch({ syntaxSections, orderedProfiles }: SyntaxSearchOptions) {
  const searchQuery = ref('')

  const normalizedQuery = computed(() => normalizeText(searchQuery.value))

  const index = computed(() => {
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

    return items.map(item => ({
      item,
      text: normalizeText([
        item.syntax,
        item.name,
        item.description,
        item.sectionTitle,
        ...item.keywords,
      ].join(' ')),
    }))
  })

  const searchGroups = computed<SearchGroup[]>(() => {
    if (!normalizedQuery.value) return []

    const groups = new Map<string, SearchGroup>()
    for (const { item, text } of index.value) {
      if (!text.includes(normalizedQuery.value)) continue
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

  function normalizeText(value: string): string {
    return value.trim().toLocaleLowerCase('zh-CN')
  }

  return { searchQuery, normalizedQuery, searchGroups, searchResultCount }
}
