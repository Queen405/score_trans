import { computed, onMounted, ref } from 'vue'
import { requireData } from '../../api/client'
import { notationApi } from '../../api/notation'
import { t } from '../../i18n'
import type { InstrumentProfileCatalog } from '../../models/types'

/** 加载演奏记号目录，按界面顺序列出可选乐器。 */
export function useSyntaxProfiles() {
  const profiles = ref<InstrumentProfileCatalog[]>([])
  const activeProfile = ref<string>('general')
  const loadingProfiles = ref(true)
  const profileError = ref('')

  const orderedProfiles = computed(() => {
    const order = ['general', 'erhu', 'ruan', 'guzheng']
    return [...profiles.value].sort(
      (left, right) => order.indexOf(left.id) - order.indexOf(right.id),
    )
  })

  onMounted(() => {
    void loadProfiles()
  })

  async function loadProfiles(): Promise<void> {
    loadingProfiles.value = true
    profileError.value = ''
    try {
      profiles.value = await requireData(notationApi.listInstrumentProfiles())
      const preferredProfile = profiles.value.find(
        (profile) => profile.id === 'general',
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

  return { activeProfile, loadingProfiles, profileError, orderedProfiles, loadProfiles }
}
