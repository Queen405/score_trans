<template>
  <div
    v-if="entries.length"
    class="related"
  >
    <h3>{{ title }}</h3>
    <button
      v-for="entry in entries"
      :key="entry.id"
      class="rel"
      @click="$emit('jump', entry.id)"
    >
      <span class="copyName">{{ entry.name }}</span>
      <code>{{ entry.notation }}</code>
      <NIcon
        :component="ChevronForwardOutline"
        :size="13"
      />
    </button>
  </div>
</template>

<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { ChevronForwardOutline } from '@vicons/ionicons5'
import type { GuideEntry } from './guide'
import type { EntryId } from './catalog'

defineProps<{ title: string; entries: GuideEntry[] }>()
defineEmits<{ jump: [id: EntryId] }>()
</script>
