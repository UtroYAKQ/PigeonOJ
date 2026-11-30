<script setup lang="ts">
import type { HighlightedToken } from "./highlighter"

defineProps<{
  token: HighlightedToken
}>()
</script>

<template>
  <span :class="token.className">{{ token.content }}</span>
</template>