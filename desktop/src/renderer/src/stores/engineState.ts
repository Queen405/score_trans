import { computed, ref } from 'vue'
import type { Engines } from '../api/engines'

export const engineState = ref<Engines>({})
export const selectedEngine = computed(() => engineState.value.default ?? 'audiveris')
