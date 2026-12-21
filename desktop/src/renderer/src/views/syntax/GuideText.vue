<template>
  <template
    v-for="(part, index) in text.split(/[「」]/)"
    :key="index"
  >
    <code v-if="index % 2">{{ part }}</code>
    <template v-else>
      {{ part }}
    </template>
  </template>
</template>

<script setup lang="ts">
defineProps<{ text: string }>()
</script>
