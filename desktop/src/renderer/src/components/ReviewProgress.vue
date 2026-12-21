<template>
  <span
    v-if="badge"
    class="review-progress"
  >{{ badge }}</span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useReviewJobs } from '../stores/reviewJobs'
import { t } from '../i18n'

const props = defineProps<{ batch: number }>()
const reviews = useReviewJobs()
const badge = computed(() => {
  const state = reviews.jobs.get(String(props.batch))
  if (!state) return ''
  if (state.paused) return t('convert.review.paused')
  if (state.pending.length) return ''
  if (state.error) return t('convert.review.error')
  return state.diff.items.length ? t('convert.review.pending', { count: state.diff.items.length }) : ''
})
</script>

<style scoped>
.review-progress { font-size: 11px; color: var(--accent); white-space: nowrap; flex-shrink: 0; }
</style>
