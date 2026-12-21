<template>
  <svg
    width="18"
    height="18"
    viewBox="0 0 18 18"
    fill="none"
    stroke="currentColor"
    stroke-width="1.25"
    aria-hidden="true"
  >
    <path
      v-if="expanded"
      d="M2.5 4H7v10H2.5Z"
      stroke="none"
      fill="currentColor"
    />
    <rect
      x="2"
      y="3.5"
      width="14"
      height="11"
      rx="1"
    />
    <path d="M7 3.5v11" />
  </svg>
</template>

<script setup lang="ts">
defineProps<{ expanded?: boolean }>()
</script>
