<template>
  <MeasureReviewDiff
    :targets="[]"
    :edit="() => false"
    :entries="entries"
    :text="text"
    :labels="currentLabels"
    :highlight="highlight ?? false"
    :grouped="true"
    :editor="null"
    @decide="decide"
  />
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import MeasureReviewDiff from './MeasureReviewDiff.vue'
import {
  decideLine,
  pendingMeasures,
  reviewItem,
  suggestions,
  type ReviewRun,
  type Suggestion,
} from '../utils/measureReview'
import { jianpuMeasureIndex } from '../utils/jianpuMeasureIndex'

const props = defineProps<{
  original: string
  proposed: string
  initialMeasureNumber?: number
  highlight?: boolean
}>()
const emit = defineEmits<{ decide: [text: string, proposed: string] }>()

const text = ref(props.original)
const run = ref<ReviewRun>({
  items: [reviewItem({
    status: 'suggestion',
    start: 0,
    original_text: props.original,
    result: props.proposed,
  })],
})
const entries = computed<Suggestion[]>(() => suggestions(run.value, text.value) ?? [])
const currentLabels = computed(() => jianpuMeasureIndex(text.value, props.initialMeasureNumber).labels)

function decide(changes: Suggestion[], accept: boolean) {
  text.value = decideLine(run.value, text.value, changes, accept)
  const pending = pendingMeasures(run.value)[0]
  emit('decide', text.value, pending?.result ?? text.value)
}
</script>
